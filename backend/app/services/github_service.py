"""GitHub URL validation and controlled shallow repository cloning service."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import stat
import threading
from urllib.parse import urlparse
from uuid import uuid4

# Prevent GitPython from raising ImportError at module import time if PATH is stale
os.environ.setdefault("GIT_PYTHON_REFRESH", "quiet")

import git
from git.exc import GitCommandError

from app.config import Settings

_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class InvalidRepositoryURLError(ValueError):
    """Raised when the provided GitHub repository URL fails strict validation."""


class RepositoryCloneError(RuntimeError):
    """Raised when cloning a GitHub repository fails or times out."""


class RepositorySizeLimitError(RuntimeError):
    """Raised when a cloned repository exceeds the configured size limit."""


@dataclass(frozen=True)
class ClonedRepository:
    """Metadata describing a cloned repository inside the controlled workspace."""

    owner: str
    repository_name: str
    normalized_url: str
    local_path: Path
    size_bytes: int


def validate_github_url(raw_url: str) -> tuple[str, str, str]:
    """Strictly validate a public github.com repository URL.

    Returns (owner, repo_name, normalized_https_url).
    Rejects local paths, non-https schemes, credentials, and non-GitHub hosts.
    """
    url = raw_url.strip()
    if not url:
        raise InvalidRepositoryURLError("GitHub repository URL is required.")

    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise InvalidRepositoryURLError(
            "Only HTTPS GitHub repository URLs are permitted."
        )

    if parsed.username or parsed.password:
        raise InvalidRepositoryURLError(
            "Repository URLs must not contain embedded credentials."
        )

    if parsed.netloc.lower() != "github.com":
        raise InvalidRepositoryURLError(
            "Only public repositories hosted on github.com are supported."
        )

    if parsed.query or parsed.fragment:
        raise InvalidRepositoryURLError(
            "Repository URL must not include query parameters or fragments."
        )

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) != 2:
        raise InvalidRepositoryURLError(
            "Provide a root GitHub repository URL in the format https://github.com/owner/repository."
        )

    owner, repo = path_parts[0], path_parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not owner or not repo:
        raise InvalidRepositoryURLError(
            "Both repository owner and repository name are required."
        )

    if ".." in owner or ".." in repo:
        raise InvalidRepositoryURLError("Invalid repository path segments.")

    if not _SLUG_RE.match(owner) or not _SLUG_RE.match(repo):
        raise InvalidRepositoryURLError(
            "Repository owner and name contain unsupported characters."
        )

    normalized_url = f"https://github.com/{owner}/{repo}"
    return owner, repo, normalized_url


def _directory_size_bytes(directory: Path) -> int:
    """Calculate total file size in bytes within a directory tree."""
    total = 0
    for item in directory.rglob("*"):
        if item.is_file() and not item.is_symlink():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def _build_safe_target_dir(workspace_dir: Path, owner: str, repo: str) -> Path:
    """Create a unique clone destination guaranteed to stay inside workspace_dir."""
    base_workspace = workspace_dir.resolve()
    base_workspace.mkdir(parents=True, exist_ok=True)

    safe_slug = re.sub(r"[^A-Za-z0-9._-]", "_", f"{owner}_{repo}")
    folder_name = f"{safe_slug}_{uuid4().hex[:8]}"
    target_dir = (base_workspace / folder_name).resolve()

    if base_workspace not in target_dir.parents:
        raise InvalidRepositoryURLError(
            "Resolved clone directory escapes the configured workspace."
        )

    return target_dir


def _map_git_error(exc: GitCommandError, url: str) -> str:
    """Translate low-level GitCommandError details into a safe, clear user message."""
    stderr = (exc.stderr or str(exc)).lower()
    if "timed out" in stderr or "timeout" in stderr:
        return f"Cloning repository timed out while fetching {url}."
    if "not found" in stderr or "repository" in stderr and "does not exist" in stderr:
        return f"Repository not found or inaccessible at {url}."
    if "authentication failed" in stderr or "could not read username" in stderr:
        return (
            f"Repository at {url} requires authentication. Only public GitHub repositories are supported."
        )
    if "could not resolve host" in stderr or "unable to access" in stderr:
        return f"Network failure while attempting to reach {url}."
    return f"Failed to clone GitHub repository at {url}."


def remove_directory_force(path: Path) -> None:
    """Remove a cloned directory tree safely on Windows (handles read-only .git objects)."""
    if not path.exists():
        return

    def _handle_readonly(func, target_path, _exc):
        try:
            os.chmod(target_path, stat.S_IWRITE)
            func(target_path)
        except OSError:
            pass

    shutil.rmtree(path, onexc=_handle_readonly)


def _resolve_git_executable() -> str:
    """Locate the git executable from PATH or standard Windows install locations."""
    found = shutil.which("git")
    if found:
        return found

    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Git" / "cmd" / "git.exe",
        Path("C:/Program Files/Git/cmd/git.exe"),
        Path("C:/Program Files (x86)/Git/cmd/git.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    raise RepositoryCloneError(
        "Git executable was not found. Install Git and ensure it is available on PATH."
    )


_workspace_leases_lock = threading.Lock()
_active_workspace_leases: dict[Path, int] = {}
_deleting_workspace_dirs: set[Path] = set()


@contextmanager
def acquire_workspace_lease(clone_dir: Path):
    """Hold an in-process lease on a cloned directory so pruning cannot delete it mid-use."""
    resolved = clone_dir.resolve()
    with _workspace_leases_lock:
        _active_workspace_leases[resolved] = _active_workspace_leases.get(resolved, 0) + 1
    try:
        yield resolved
    finally:
        with _workspace_leases_lock:
            remaining = _active_workspace_leases.get(resolved, 0) - 1
            if remaining <= 0:
                _active_workspace_leases.pop(resolved, None)
            else:
                _active_workspace_leases[resolved] = remaining


@contextmanager
def acquire_latest_clone_lease(workspace_dir: Path, owner: str, repo: str):
    """Atomically locate and lease the newest cloned directory for (owner, repo)."""
    base_workspace = workspace_dir.resolve()
    prefix = f"{owner}_{repo}_"
    chosen: Path | None = None

    with _workspace_leases_lock:
        if base_workspace.is_dir():
            candidates = [
                p
                for p in base_workspace.iterdir()
                if p.is_dir()
                and not p.is_symlink()
                and p.name.startswith(prefix)
                and p.resolve() not in _deleting_workspace_dirs
            ]
            if candidates:
                candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
                chosen = candidates[0].resolve()
                if base_workspace in chosen.parents:
                    _active_workspace_leases[chosen] = (
                        _active_workspace_leases.get(chosen, 0) + 1
                    )
                else:
                    chosen = None

    try:
        yield chosen
    finally:
        if chosen is not None:
            with _workspace_leases_lock:
                remaining = _active_workspace_leases.get(chosen, 0) - 1
                if remaining <= 0:
                    _active_workspace_leases.pop(chosen, None)
                else:
                    _active_workspace_leases[chosen] = remaining


def prune_old_workspace_clones(
    workspace_dir: Path,
    keep_count: int,
    exclude_path: Path | None = None,
) -> int:
    """Prune oldest unleased cloned subdirectories beyond keep_count to bound disk usage."""
    base_workspace = workspace_dir.resolve()
    if not base_workspace.is_dir():
        return 0

    resolved_exclude = exclude_path.resolve() if exclude_path else None
    to_delete: list[Path] = []

    with _workspace_leases_lock:
        clone_dirs: list[Path] = []
        for item in base_workspace.iterdir():
            if item.is_symlink() or not item.is_dir():
                continue
            resolved_item = item.resolve()
            if base_workspace not in resolved_item.parents:
                continue
            if resolved_item == resolved_exclude or resolved_item in _deleting_workspace_dirs:
                continue
            clone_dirs.append(resolved_item)

        clone_dirs.sort(key=lambda item: item.stat().st_mtime, reverse=True)
        retained_other = max(0, keep_count - (1 if resolved_exclude else 0))

        for candidate in clone_dirs[retained_other:]:
            if _active_workspace_leases.get(candidate, 0) > 0:
                continue
            _deleting_workspace_dirs.add(candidate)
            to_delete.append(candidate)

    removed = 0
    try:
        for stale_dir in to_delete:
            remove_directory_force(stale_dir)
            removed += 1
    finally:
        with _workspace_leases_lock:
            for stale_dir in to_delete:
                _deleting_workspace_dirs.discard(stale_dir)
    return removed


def clone_public_repository(github_url: str, settings: Settings) -> ClonedRepository:
    """Validate and shallow-clone a public GitHub repository into workspace_dir."""
    owner, repo_name, normalized_url = validate_github_url(github_url)
    git_executable = _resolve_git_executable()
    git.refresh(git_executable)

    target_dir = _build_safe_target_dir(settings.workspace_dir, owner, repo_name)
    clone_url = f"{normalized_url}.git"

    clone_env = os.environ.copy()
    clone_env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            "GCM_INTERACTIVE": "never",
            "GIT_ASKPASS": "",
            "GIT_HTTP_LOW_SPEED_LIMIT": "1000",
            "GIT_HTTP_LOW_SPEED_TIME": str(min(settings.git_clone_timeout_seconds, 30)),
        }
    )

    clone_kwargs: dict[str, object] = {
        "url": clone_url,
        "to_path": str(target_dir),
        "depth": 1,
        "single_branch": True,
        "no_tags": True,
        "env": clone_env,
    }
    # GitPython's kill_after_timeout relies on POSIX signals and fails on Windows
    if os.name != "nt":
        clone_kwargs["kill_after_timeout"] = settings.git_clone_timeout_seconds

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(git.Repo.clone_from, **clone_kwargs)
        future.result(timeout=settings.git_clone_timeout_seconds)
    except FutureTimeoutError as exc:
        remove_directory_force(target_dir)
        raise RepositoryCloneError(
            f"Cloning repository timed out after {settings.git_clone_timeout_seconds}s while fetching {normalized_url}."
        ) from exc
    except GitCommandError as exc:
        remove_directory_force(target_dir)
        raise RepositoryCloneError(_map_git_error(exc, normalized_url)) from exc
    except OSError as exc:
        remove_directory_force(target_dir)
        raise RepositoryCloneError(
            f"Unable to execute git clone for {normalized_url}: {exc}"
        ) from exc
    finally:
        executor.shutdown(wait=False)

    size_bytes = _directory_size_bytes(target_dir)
    max_bytes = settings.max_repo_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        remove_directory_force(target_dir)
        raise RepositorySizeLimitError(
            f"Repository exceeds the maximum allowed size of {settings.max_repo_size_mb} MB."
        )

    prune_old_workspace_clones(
        workspace_dir=settings.workspace_dir,
        keep_count=settings.max_workspace_clones,
        exclude_path=target_dir,
    )

    return ClonedRepository(
        owner=owner,
        repository_name=repo_name,
        normalized_url=normalized_url,
        local_path=target_dir,
        size_bytes=size_bytes,
    )
