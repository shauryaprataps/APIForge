"""Deterministic offline regression test suite for Milestone 2: Repository Analysis."""

from concurrent.futures import TimeoutError as FutureTimeoutError
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from git.exc import GitCommandError
from google.genai.errors import APIError
from pydantic import SecretStr, ValidationError

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.repository_agent import (
    GeminiAnalysisError,
    GeminiConfigurationError,
    _GeminiAnalysisPayload,
    analyze_repository_with_gemini,
    run_repository_analysis,
)
from app.config import DEFAULT_WORKSPACE_DIR, Settings
from app.main import app
from app.models.repository import (
    ImportantFile,
    RecommendedIntegrationFile,
    RepositoryAnalysisResponse,
    RepositoryAnalyzeRequest,
)
from app.services.github_service import (
    InvalidRepositoryURLError,
    RepositoryCloneError,
    RepositorySizeLimitError,
    _build_safe_target_dir,
    clone_public_repository,
    remove_directory_force,
    validate_github_url,
)
from app.services.repository_scanner import scan_repository
from app.utils.file_filters import (
    ScanLimits,
    is_excluded_directory,
    is_excluded_file,
    read_safe_text_file,
    sanitize_source_content,
)


def _write_repo_file(base_dir: Path, rel_path: str, content: str | bytes) -> Path:
    """Create a file relative to a temporary repository directory."""
    full_path = base_dir / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        full_path.write_bytes(content)
    else:
        full_path.write_text(content, encoding="utf-8")
    return full_path


def _sample_scan_result():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_repo_file(
            root,
            "package.json",
            '{"name": "demo-app", "description": "Sample frontend", "dependencies": {"react": "^18.2.0", "axios": "^1.7.0"}}',
        )
        _write_repo_file(
            root,
            "src/App.jsx",
            "export default function App() { return <main>Demo</main>; }\n",
        )
        _write_repo_file(
            root,
            "src/services/api.js",
            "import axios from 'axios';\nexport const client = axios.create({ baseURL: '/api' });\n",
        )
        return scan_repository(root, "demo-app", ScanLimits())


class TestGitHubURLValidation(unittest.TestCase):
    """A. Strict GitHub repository URL validation."""

    def test_valid_public_github_urls(self):
        owner, repo, norm = validate_github_url("  https://github.com/facebook/create-react-app  ")
        self.assertEqual((owner, repo, norm), ("facebook", "create-react-app", "https://github.com/facebook/create-react-app"))

        owner2, repo2, norm2 = validate_github_url("https://GITHUB.COM/vercel/next.js.git")
        self.assertEqual((owner2, repo2, norm2), ("vercel", "next.js", "https://github.com/vercel/next.js"))

    def test_invalid_formats_schemes_hosts_credentials_and_paths_rejected(self):
        bad_urls = [
            "",
            "   ",
            "not-a-url",
            "/local/path/to/repo",
            "C:\\Users\\demo\\repo",
            "http://github.com/owner/repo",
            "git://github.com/owner/repo.git",
            "file:///tmp/repo",
            "https://gitlab.com/owner/repo",
            "https://github.com.evil.example/owner/repo",
            "https://user:secret@github.com/owner/repo",
            "https://token@github.com/owner/repo",
            "https://github.com/only-owner",
            "https://github.com/owner/repo/tree/main",
            "https://github.com/owner/repo?tab=readme",
            "https://github.com/owner/repo#readme",
            "https://github.com/../repo",
            "https://github.com/owner/bad$repo",
            "https://github.com/owner/.git",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(InvalidRepositoryURLError):
                    validate_github_url(url)

    def test_request_schema_trims_and_rejects_blank(self):
        req = RepositoryAnalyzeRequest(github_url="  https://github.com/owner/repo  ")
        self.assertEqual(req.github_url, "https://github.com/owner/repo")
        with self.assertRaises(ValueError):
            RepositoryAnalyzeRequest(github_url="   ")


@contextmanager
def _managed_test_workspace():
    """Create a disposable subfolder under DEFAULT_WORKSPACE_DIR and clean it up reliably."""
    ws = DEFAULT_WORKSPACE_DIR / f"_test_ws_{uuid4().hex[:8]}"
    ws.mkdir(parents=True, exist_ok=True)
    try:
        yield ws
    finally:
        remove_directory_force(ws)


class TestRepositoryCloning(unittest.TestCase):
    """B. Controlled shallow cloning, timeout, size limits, and cleanup."""

    def test_successful_shallow_clone_within_workspace(self):
        with _managed_test_workspace() as workspace:
            settings = Settings(workspace_dir=workspace, git_clone_timeout_seconds=30, max_repo_size_mb=10)

            def fake_clone_from(*, url, to_path, depth, single_branch, no_tags, env, **kwargs):
                self.assertEqual(url, "https://github.com/facebook/create-react-app.git")
                self.assertEqual(depth, 1)
                self.assertTrue(single_branch)
                self.assertTrue(no_tags)
                self.assertEqual(env.get("GIT_TERMINAL_PROMPT"), "0")
                target = Path(to_path)
                target.mkdir(parents=True, exist_ok=True)
                (target / "README.md").write_text("# Demo\n", encoding="utf-8")

            with (
                patch("app.services.github_service._resolve_git_executable", return_value="git"),
                patch("app.services.github_service.git.refresh"),
                patch("app.services.github_service.git.Repo.clone_from", side_effect=fake_clone_from),
            ):
                cloned = clone_public_repository("https://github.com/facebook/create-react-app", settings)

            self.assertEqual(cloned.owner, "facebook")
            self.assertEqual(cloned.repository_name, "create-react-app")
            self.assertEqual(cloned.normalized_url, "https://github.com/facebook/create-react-app")
            self.assertEqual(cloned.local_path.parent, workspace.resolve())
            self.assertGreater(cloned.size_bytes, 0)

    def test_clone_failure_cleans_up_workspace_and_maps_safe_errors(self):
        with _managed_test_workspace() as workspace:
            settings = Settings(workspace_dir=workspace)

            def failing_clone(*, to_path, **kwargs):
                Path(to_path).mkdir(parents=True, exist_ok=True)
                (Path(to_path) / "partial.txt").write_text("partial", encoding="utf-8")
                raise GitCommandError(["git", "clone"], 128, stderr="fatal: repository not found")

            with (
                patch("app.services.github_service._resolve_git_executable", return_value="git"),
                patch("app.services.github_service.git.refresh"),
                patch("app.services.github_service.git.Repo.clone_from", side_effect=failing_clone),
            ):
                with self.assertRaises(RepositoryCloneError) as ctx:
                    clone_public_repository("https://github.com/owner/missing-repo", settings)

            self.assertIn("Repository not found", str(ctx.exception))
            self.assertEqual(list(workspace.iterdir()), [])

    def test_clone_timeout_cleans_up_workspace(self):
        with _managed_test_workspace() as workspace:
            settings = Settings(workspace_dir=workspace, git_clone_timeout_seconds=10)

            mock_future = MagicMock()
            mock_future.result.side_effect = FutureTimeoutError()

            def submit_side_effect(fn, **kwargs):
                Path(kwargs["to_path"]).mkdir(parents=True, exist_ok=True)
                return mock_future

            with (
                patch("app.services.github_service._resolve_git_executable", return_value="git"),
                patch("app.services.github_service.git.refresh"),
                patch("app.services.github_service.ThreadPoolExecutor") as mock_pool,
            ):
                mock_pool.return_value.submit.side_effect = submit_side_effect
                with self.assertRaises(RepositoryCloneError) as ctx:
                    clone_public_repository("https://github.com/owner/slow-repo", settings)

            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertEqual(list(workspace.iterdir()), [])

    def test_repository_size_limit_enforced_and_directory_removed(self):
        with _managed_test_workspace() as workspace:
            settings = Settings(workspace_dir=workspace, max_repo_size_mb=1)

            def big_clone(*, to_path, **kwargs):
                Path(to_path).mkdir(parents=True, exist_ok=True)
                (Path(to_path) / "big.txt").write_text("x", encoding="utf-8")

            with (
                patch("app.services.github_service._resolve_git_executable", return_value="git"),
                patch("app.services.github_service.git.refresh"),
                patch("app.services.github_service.git.Repo.clone_from", side_effect=big_clone),
                patch("app.services.github_service._directory_size_bytes", return_value=2 * 1024 * 1024),
            ):
                with self.assertRaises(RepositorySizeLimitError) as ctx:
                    clone_public_repository("https://github.com/owner/huge-repo", settings)

            self.assertIn("maximum allowed size", str(ctx.exception))
            self.assertEqual(list(workspace.iterdir()), [])

    def test_target_directory_stays_contained_inside_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside_ws = Path(tmp) / "outside_ws"
            with self.assertRaises(ValidationError):
                Settings(workspace_dir=outside_ws)
            safe_dir = _build_safe_target_dir(outside_ws, "owner", "repo")
            self.assertEqual(safe_dir.parent, outside_ws.resolve())
            sanitized_dir = _build_safe_target_dir(outside_ws, "..", "..")
            self.assertEqual(sanitized_dir.parent, outside_ws.resolve())


class TestFileFilteringAndSanitization(unittest.TestCase):
    """C. File exclusions, limits, symlinks, and secret redaction."""

    def test_directory_and_file_exclusions(self):
        for skipped_dir in (".git", "node_modules", "dist", "build", ".venv", "__pycache__", ".next"):
            self.assertTrue(is_excluded_directory(skipped_dir))
        self.assertFalse(is_excluded_directory("src"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            allowed = _write_repo_file(root, "src/index.js", "export const ok = true;\n")
            env_file = _write_repo_file(root, ".env.local", "SECRET=1234567890")
            creds = _write_repo_file(root, "credentials.json", "{}")
            svc_acct = _write_repo_file(root, "service-account-prod.json", "{}")
            lockfile = _write_repo_file(root, "package-lock.json", "{}")
            png = _write_repo_file(root, "logo.png", b"\x89PNG\r\n\x1a\n")
            minified = _write_repo_file(root, "app.min.js", "var a=1;")
            oversized = _write_repo_file(root, "huge.js", "a" * 500)
            binary_with_null = _write_repo_file(root, "blob.txt", b"hello\x00world")

            self.assertEqual(is_excluded_file(allowed, 200), (False, None))
            self.assertEqual(is_excluded_file(env_file, 200)[0], True)
            self.assertEqual(is_excluded_file(creds, 200)[0], True)
            self.assertEqual(is_excluded_file(svc_acct, 200)[0], True)
            self.assertEqual(is_excluded_file(lockfile, 200)[0], True)
            self.assertEqual(is_excluded_file(png, 200)[0], True)
            self.assertEqual(is_excluded_file(minified, 200)[0], True)
            self.assertEqual(is_excluded_file(oversized, 200), (True, "exceeds_max_file_size"))
            self.assertIsNone(read_safe_text_file(binary_with_null, 200))

            # Symlinks are always excluded (mocked on Windows without SeCreateSymbolicLinkPrivilege)
            with patch.object(Path, "is_symlink", return_value=True):
                self.assertEqual(is_excluded_file(allowed, 200), (True, "symlink"))

    def test_secret_redaction_strips_keys_tokens_and_assignments(self):
        fake_pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
        fake_google = "AIza" + "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
        fake_github = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3"
        fake_aws = "AKIA1234567890ABCDEF"
        raw = (
            f"{fake_pem}\n"
            f'const googleKey = "{fake_google}";\n'
            f'const gh = "{fake_github}";\n'
            f'const aws = "{fake_aws}";\n'
            'const db_password = "supersecretpassword123";\n'
            'api_key: "another-secret-value-here"\n'
        )
        redacted = sanitize_source_content(raw)
        self.assertIn("[REDACTED_PRIVATE_KEY]", redacted)
        self.assertIn("[REDACTED_TOKEN]", redacted)
        self.assertIn("[REDACTED_SECRET]", redacted)
        self.assertNotIn("MIIEpAIBAAKCAQEA", redacted)
        self.assertNotIn(fake_google, redacted)
        self.assertNotIn(fake_github, redacted)
        self.assertNotIn(fake_aws, redacted)
        self.assertNotIn("supersecretpassword123", redacted)
        self.assertNotIn("another-secret-value-here", redacted)


class TestRepositoryScanner(unittest.TestCase):
    """D. Deterministic language, framework, dependency, tree, and snippet scanning."""

    def test_framework_dependency_detection_and_build_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_repo_file(
                root,
                "package.json",
                '{"name": "web-app", "description": "React frontend", "dependencies": {"react": "^18.3.0", "axios": "^1.7.0"}}',
            )
            _write_repo_file(root, "requirements.txt", "fastapi==0.115.0\npydantic>=2.0\n# comment\n")
            _write_repo_file(root, "src/App.jsx", "export default function App() { return <div />; }\n")
            _write_repo_file(root, "src/services/api.js", "import axios from 'axios';\nexport default axios;\n")
            _write_repo_file(root, "app/main.py", "from fastapi import FastAPI\napp = FastAPI()\n")
            _write_repo_file(root, "node_modules/pkg/index.js", "ignored")
            _write_repo_file(root, "dist/bundle.js", "ignored")
            _write_repo_file(root, ".env", "GEMINI_API_KEY=secretvalue1234")
            _write_repo_file(root, "packages/subapp/package.json", '{"name": "subapp"}')

            scan = scan_repository(root, "fallback-name", ScanLimits())

            self.assertEqual(scan.project_name, "web-app")
            self.assertEqual(scan.package_manager, "npm")
            self.assertIn("React", scan.frameworks)
            self.assertIn("Axios", scan.frameworks)
            self.assertIn("FastAPI", scan.frameworks)
            self.assertIn("Pydantic", scan.frameworks)
            self.assertEqual(scan.dependencies, ["react", "axios", "fastapi", "pydantic"])
            self.assertIn("JavaScript", scan.languages)
            self.assertIn("Python", scan.languages)
            self.assertIn("src/App.jsx", scan.scanned_files)
            self.assertIn("packages/subapp/package.json", scan.config_files)
            self.assertFalse(any("node_modules" in p or p.startswith("dist/") or p == ".env" for p in scan.scanned_files))
            self.assertGreaterEqual(scan.excluded_file_count, 1)
            snippet_paths = [s.path for s in scan.snippets]
            self.assertIn("package.json", snippet_paths)
            self.assertIn("packages/subapp/package.json", snippet_paths)

    def test_scan_limits_file_count_and_ai_snippet_caps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx in range(10):
                _write_repo_file(root, f"src/file_{idx}.js", f"export const v{idx} = '{'x' * 300}';\n")

            limits = ScanLimits(max_scanned_files=4, max_file_size_bytes=5000, max_ai_files=2, max_ai_context_chars=1200)
            scan = scan_repository(root, "capped-repo", limits)

            self.assertTrue(scan.scan_truncated)
            self.assertEqual(len(scan.scanned_files), 4)
            self.assertLessEqual(len(scan.snippets), 2)
            self.assertLessEqual(sum(len(s.content) for s in scan.snippets), 1200)

    def test_empty_repository_returns_safe_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = scan_repository(root, "empty-repo", ScanLimits())
            self.assertEqual(scan.project_name, "empty-repo")
            self.assertEqual(scan.package_manager, "unknown")
            self.assertEqual(scan.languages, ["Unknown"])
            self.assertEqual(scan.frameworks, [])
            self.assertEqual(scan.dependencies, [])
            self.assertEqual(scan.scanned_files, [])
            self.assertEqual(scan.snippets, [])


class TestRepositoryAgentAndAPI(unittest.TestCase):
    """E. Gemini Repository Agent mocking, grounding, retries, and FastAPI endpoint."""

    def test_successful_grounded_analysis_filters_ungrounded_paths(self):
        scan = _sample_scan_result()
        settings = Settings(gemini_api_key=SecretStr("test-non-live-key"))

        payload = _GeminiAnalysisPayload(
            important_files=[
                ImportantFile(path="src/App.jsx", purpose="Root component"),
                ImportantFile(path="src/invented/Hallucinated.jsx", purpose="Fake file"),
            ],
            architecture_summary="React frontend with axios service.",
            existing_api_patterns=["axios client in src/services/api.js"],
            recommended_integration_files=[
                RecommendedIntegrationFile(path="./src/services/api.js", action="modify", reason="Add method"),
                RecommendedIntegrationFile(path="src/does-not-exist.js", action="modify", reason="Invalid modify"),
                RecommendedIntegrationFile(path="src/services/newApi.js", action="create", reason="Valid create"),
                RecommendedIntegrationFile(path="../escape.js", action="create", reason="Path traversal"),
                RecommendedIntegrationFile(path="/etc/passwd", action="create", reason="Absolute path traversal"),
                RecommendedIntegrationFile(path="C:\\Windows\\escape.js", action="create", reason="Drive path traversal"),
            ],
            integration_considerations=["Handle errors cleanly."],
        )
        mock_resp = MagicMock()
        mock_resp.text = payload.model_dump_json()

        with patch("app.agents.repository_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = mock_resp
            result = analyze_repository_with_gemini(
                "https://github.com/owner/demo-app", scan, settings
            )

        self.assertEqual(result.analysis_status, "completed")
        self.assertEqual([f.path for f in result.important_files], ["src/App.jsx"])
        self.assertEqual(
            [(r.path, r.action) for r in result.recommended_integration_files],
            [("src/services/api.js", "modify"), ("src/services/newApi.js", "create")],
        )

    def test_malformed_json_and_missing_required_fields_raise_analysis_error(self):
        scan = _sample_scan_result()
        settings = Settings(gemini_api_key=SecretStr("test-non-live-key"))

        for bad_text in ("{not json", '{"important_files": []}', ""):
            mock_resp = MagicMock()
            mock_resp.text = bad_text
            with patch("app.agents.repository_agent.genai.Client") as mock_client:
                mock_client.return_value.models.generate_content.return_value = mock_resp
                with self.assertRaises(GeminiAnalysisError):
                    analyze_repository_with_gemini("https://github.com/owner/demo", scan, settings)

    def test_rate_limit_retries_and_exhaustion(self):
        scan = _sample_scan_result()
        settings = Settings(gemini_api_key=SecretStr("test-non-live-key"))
        valid_json = _GeminiAnalysisPayload(architecture_summary="Recovered after 429.").model_dump_json()
        ok_resp = MagicMock()
        ok_resp.text = valid_json
        rate_limit_exc = APIError(429, {"error": {"message": "Quota exceeded"}}, None)

        # Transient 429 followed by success
        with (
            patch("app.agents.repository_agent.time.sleep") as mock_sleep,
            patch("app.agents.repository_agent.genai.Client") as mock_client,
        ):
            mock_client.return_value.models.generate_content.side_effect = [rate_limit_exc, ok_resp]
            res = analyze_repository_with_gemini("https://github.com/owner/demo", scan, settings)
        self.assertEqual(res.architecture_summary, "Recovered after 429.")
        self.assertEqual(mock_sleep.call_count, 1)

        # Exhausted 3 attempts
        with (
            patch("app.agents.repository_agent.time.sleep") as mock_sleep,
            patch("app.agents.repository_agent.genai.Client") as mock_client,
        ):
            mock_client.return_value.models.generate_content.side_effect = rate_limit_exc
            with self.assertRaises(GeminiAnalysisError):
                analyze_repository_with_gemini("https://github.com/owner/demo", scan, settings)
        self.assertEqual(mock_sleep.call_count, 2)

    def test_secret_safe_config_and_workspace_cleanup_on_agent_failure(self):
        missing_key = Settings(gemini_api_key=None)
        placeholder_key = Settings(gemini_api_key=SecretStr("PASTE_KEY_LOCALLY"))
        secret_key = "test-secret-value-never-leaked"
        live_settings = Settings(gemini_api_key=SecretStr(secret_key))
        scan = _sample_scan_result()

        for cfg in (missing_key, placeholder_key):
            with self.assertRaises(GeminiConfigurationError) as ctx:
                analyze_repository_with_gemini("https://github.com/owner/demo", scan, cfg)
            self.assertNotIn("PASTE_KEY_LOCALLY", str(ctx.exception))

        # Generic client error does not leak API key, and run_repository_analysis cleans up clone dir
        with tempfile.TemporaryDirectory() as tmp:
            fake_clone_dir = Path(tmp) / "cloned_repo"
            fake_clone_dir.mkdir(parents=True, exist_ok=True)
            _write_repo_file(fake_clone_dir, "package.json", '{"name": "demo"}')

            mock_cloned = MagicMock()
            mock_cloned.local_path = fake_clone_dir
            mock_cloned.repository_name = "demo"
            mock_cloned.normalized_url = "https://github.com/owner/demo"

            with (
                patch("app.agents.repository_agent.clone_public_repository", return_value=mock_cloned),
                patch("app.agents.repository_agent.genai.Client") as mock_client,
            ):
                mock_client.return_value.models.generate_content.side_effect = RuntimeError("Network reset")
                with self.assertRaises(GeminiAnalysisError) as ctx:
                    run_repository_analysis("https://github.com/owner/demo", live_settings)

            self.assertNotIn(secret_key, str(ctx.exception))
            self.assertFalse(fake_clone_dir.exists())

    def test_repository_analyze_api_endpoint_mapping(self):
        client = TestClient(app)
        self.assertEqual(client.post("/api/repository/analyze", json={}).status_code, 422)

        with patch(
            "app.main.run_repository_analysis",
            side_effect=InvalidRepositoryURLError("Only HTTPS GitHub repository URLs are permitted."),
        ):
            self.assertEqual(
                client.post(
                    "/api/repository/analyze",
                    json={"github_url": "http://github.com/owner/repo"},
                ).status_code,
                400,
            )

        mock_result = RepositoryAnalysisResponse(
            repository_name="demo",
            repository_url="https://github.com/owner/demo",
            architecture_summary="Grounded summary",
            analysis_status="completed",
        )
        with patch("app.main.run_repository_analysis", return_value=mock_result):
            resp = client.post(
                "/api/repository/analyze",
                json={"github_url": "https://github.com/owner/demo"},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["repository_name"], "demo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
