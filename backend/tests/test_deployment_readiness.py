"""Deployment readiness tests: CORS, IP-trust rate limiting, workspace lease safety, and pruning."""

import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import DEFAULT_WORKSPACE_DIR, Settings
from app.main import app, settings as app_settings
from app.models.repository import RepositoryAnalysisResponse
from app.services.github_service import (
    acquire_latest_clone_lease,
    acquire_workspace_lease,
    prune_old_workspace_clones,
    remove_directory_force,
)
from app.utils.rate_limiter import (
    _MAX_TRACKED_CLIENTS,
    ConcurrencyLimitExceededError,
    PublicAPILimiter,
    RateLimitExceededError,
    extract_client_ip,
    get_public_api_limiter,
)


def _mock_request(peer_host: str, xff: str = "") -> SimpleNamespace:
    headers = {"x-forwarded-for": xff} if xff else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer_host), headers=headers)


class TestDeploymentReadiness(unittest.TestCase):
    """Verify CORS, trusted IP extraction, rate/concurrency limits, and workspace safety."""

    def tearDown(self) -> None:
        get_public_api_limiter(app_settings).reset()

    def test_allowed_origins_normalizes_slashes_and_rejects_wildcard(self):
        cfg = Settings(
            allowed_origins="https://apiforge.vercel.app/, *, http://localhost:5173/"
        )
        self.assertEqual(
            cfg.allowed_origins,
            ["https://apiforge.vercel.app", "http://localhost:5173"],
        )

    def test_cors_allows_configured_origin_and_blocks_arbitrary_origin(self):
        client = TestClient(app)
        allowed_origin = app_settings.allowed_origins[0]
        ok_resp = client.get("/health", headers={"Origin": allowed_origin})
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.headers.get("access-control-allow-origin"), allowed_origin)

        disallowed_resp = client.get("/health", headers={"Origin": "https://evil.example.com"})
        self.assertEqual(disallowed_resp.status_code, 200)
        self.assertIsNone(disallowed_resp.headers.get("access-control-allow-origin"))

    def test_client_ip_ignores_spoofed_xff_and_normalizes_ipv6_mapped(self):
        # Direct public caller sending fake X-Forwarded-For cannot spoof bucket identity
        direct_req = _mock_request("198.51.100.42", xff="1.2.3.4, 5.6.7.8")
        self.assertEqual(extract_client_ip(direct_req), "198.51.100.42")

        # IPv4-mapped IPv6 unwraps cleanly to canonical IPv4
        mapped_req = _mock_request("::ffff:198.51.100.42")
        self.assertEqual(extract_client_ip(mapped_req), "198.51.100.42")

        # Behind trusted private/CGNAT proxy (e.g. Render ingress), attacker's leftmost spoofed IP is ignored
        proxied_req = _mock_request("100.64.10.2", xff="9.9.9.9, 203.0.113.77, 10.0.1.5")
        self.assertEqual(extract_client_ip(proxied_req), "203.0.113.77")

    def test_rate_limiter_enforces_quota_concurrency_and_bounded_memory(self):
        limiter = PublicAPILimiter(max_requests=2, window_seconds=60, max_concurrent_jobs=1)

        limiter.acquire("203.0.113.10")
        with self.assertRaises(ConcurrencyLimitExceededError):
            limiter.acquire("203.0.113.11")
        limiter.release()

        limiter.acquire("203.0.113.10")
        limiter.release()

        with self.assertRaises(RateLimitExceededError) as ctx:
            limiter.acquire("203.0.113.10")
        self.assertGreaterEqual(ctx.exception.retry_after_seconds, 1)

        # High-cardinality IP flood stays bounded at _MAX_TRACKED_CLIENTS
        flood_limiter = PublicAPILimiter(max_requests=5, window_seconds=60, max_concurrent_jobs=50)
        for i in range(_MAX_TRACKED_CLIENTS + 250):
            flood_limiter.acquire(f"client-{i}")
            flood_limiter.release()
        self.assertLessEqual(len(flood_limiter._buckets), _MAX_TRACKED_CLIENTS)

    def test_concurrent_threads_never_exceed_max_concurrent_jobs(self):
        limiter = PublicAPILimiter(max_requests=100, window_seconds=60, max_concurrent_jobs=2)
        active = 0
        peak = 0
        rejected = 0
        counter_lock = threading.Lock()
        barrier = threading.Barrier(6)

        def worker(idx: int) -> None:
            nonlocal active, peak, rejected
            barrier.wait()
            try:
                limiter.acquire(f"203.0.113.{idx}")
            except ConcurrencyLimitExceededError:
                with counter_lock:
                    rejected += 1
                return
            try:
                with counter_lock:
                    active += 1
                    peak = max(peak, active)
                time.sleep(0.05)
            finally:
                with counter_lock:
                    active -= 1
                limiter.release()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertLessEqual(peak, 2)
        self.assertGreaterEqual(rejected, 1)

    def test_public_endpoint_returns_429_without_blocking_health_checks_or_spoofable_xff(self):
        client = TestClient(app)
        limiter = get_public_api_limiter(app_settings)
        limiter.reset()

        mock_repo_out = RepositoryAnalysisResponse(
            repository_name="demo",
            repository_url="https://github.com/owner/demo",
            architecture_summary="Ok",
            analysis_status="completed",
        )

        with (
            patch.object(app_settings, "rate_limit_requests", 2),
            patch.object(app_settings, "rate_limit_window_seconds", 60),
            patch("app.main.run_repository_analysis", return_value=mock_repo_out),
        ):
            # Attacker rotates fake X-Forwarded-For headers from direct non-proxy peer; still throttled on 3rd request
            for spoof in ("1.1.1.1", "2.2.2.2"):
                ok = client.post(
                    "/api/repository/analyze",
                    json={"github_url": "https://github.com/owner/demo"},
                    headers={"X-Forwarded-For": spoof},
                )
                self.assertEqual(ok.status_code, 200)

            limited = client.post(
                "/api/repository/analyze",
                json={"github_url": "https://github.com/owner/demo"},
                headers={"X-Forwarded-For": "3.3.3.3"},
            )
            self.assertEqual(limited.status_code, 429)
            self.assertIn("retry-after", {k.lower() for k in limited.headers.keys()})
            self.assertEqual(limited.json()["error"], "RateLimitExceeded")

            # /health remains unaffected for platform liveness probes
            self.assertEqual(client.get("/health").status_code, 200)

    def test_workspace_prune_respects_active_leases_and_caps_disk_growth(self):
        ws = DEFAULT_WORKSPACE_DIR / f"_test_prune_{uuid4().hex[:8]}"
        ws.mkdir(parents=True, exist_ok=True)
        try:
            (ws / ".gitkeep").write_text("", encoding="utf-8")
            created_dirs = []
            base_time = time.time() - 100
            for idx in range(4):
                d = ws / f"owner_repo_{idx}"
                d.mkdir()
                (d / "f.txt").write_text("x", encoding="utf-8")
                os.utime(d, (base_time + idx * 10, base_time + idx * 10))
                created_dirs.append(d)

            oldest_leased = created_dirs[0]
            newest = created_dirs[-1]

            # While oldest_leased has an active reader/scanner lease, pruning must NOT delete it
            with acquire_workspace_lease(oldest_leased):
                removed = prune_old_workspace_clones(ws, keep_count=2, exclude_path=newest)
                self.assertEqual(removed, 1)
                self.assertTrue(oldest_leased.exists())
                self.assertFalse(created_dirs[1].exists())

            # Latest clone helper leases the newest directory for (owner, repo)
            with acquire_latest_clone_lease(ws, "owner", "repo") as leased_latest:
                self.assertEqual(leased_latest, newest.resolve())
                # Pruning again now removes unleased oldest_leased
                removed_after = prune_old_workspace_clones(ws, keep_count=2, exclude_path=leased_latest)
                self.assertEqual(removed_after, 1)
                self.assertFalse(oldest_leased.exists())

            remaining = sorted(p.name for p in ws.iterdir())
            self.assertEqual(remaining, [".gitkeep", "owner_repo_2", "owner_repo_3"])
        finally:
            remove_directory_force(ws)


if __name__ == "__main__":
    unittest.main(verbosity=2)
