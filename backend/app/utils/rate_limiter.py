"""Lightweight in-memory rate limiting and concurrency guard for public AI endpoints."""

from collections import OrderedDict, deque
from collections.abc import AsyncIterator
import ipaddress
import threading
import time

from fastapi import Request

from app.config import Settings

_MAX_TRACKED_CLIENTS = 2048


class RateLimitExceededError(RuntimeError):
    """Raised when a client exceeds the allowed request quota within a window."""

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, retry_after_seconds)


class ConcurrencyLimitExceededError(RuntimeError):
    """Raised when simultaneous expensive backend jobs reach configured capacity."""

    def __init__(self, message: str, retry_after_seconds: int = 5) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, retry_after_seconds)


def _normalize_ip_str(raw_ip: str) -> str | None:
    """Parse an IPv4/IPv6 string and unwrap IPv4-mapped IPv6 addresses consistently."""
    try:
        ip_obj = ipaddress.ip_address(raw_ip.strip())
    except ValueError:
        return None
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped
    return ip_obj.compressed


_TRUSTED_PROXY_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _is_trusted_proxy_ip(raw_ip: str) -> bool:
    """Return True if the direct peer IP belongs to a private/loopback/CGNAT reverse proxy."""
    try:
        ip_obj = ipaddress.ip_address(raw_ip.strip())
    except ValueError:
        return False
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped
    return any(ip_obj in net for net in _TRUSTED_PROXY_NETWORKS)


def extract_client_ip(request: Request) -> str:
    """Resolve client IP without trusting spoofable leftmost X-Forwarded-For values.

    - Direct public connections ignore X-Forwarded-For completely and use peer IP.
    - Behind a trusted private/loopback proxy (e.g. Render ingress), inspect X-Forwarded-For
      from right to left and take the rightmost valid public client IP appended by the edge.
    """
    peer_host = request.client.host.strip() if (request.client and request.client.host) else ""
    normalized_peer = _normalize_ip_str(peer_host)

    # Ignore forwarding headers unless the direct socket peer is a local/private reverse proxy.
    if normalized_peer and _is_trusted_proxy_ip(normalized_peer):
        forwarded_for = request.headers.get("x-forwarded-for", "").strip()
        if forwarded_for:
            valid_hops = [
                norm
                for part in forwarded_for.split(",")
                if (norm := _normalize_ip_str(part)) is not None
            ]
            for hop_ip in reversed(valid_hops):
                if not _is_trusted_proxy_ip(hop_ip):
                    return hop_ip
            if valid_hops:
                return valid_hops[-1]

    return normalized_peer or peer_host or "unknown"


class PublicAPILimiter:
    """Thread-safe per-IP sliding-window limiter plus bounded job concurrency."""

    def __init__(
        self,
        max_requests: int = 20,
        window_seconds: int = 300,
        max_concurrent_jobs: int = 4,
    ) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1, window_seconds)
        self._max_concurrent = max(1, max_concurrent_jobs)
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._active_jobs = 0

    def configure(
        self, max_requests: int, window_seconds: int, max_concurrent_jobs: int
    ) -> None:
        """Update active limits (useful in tests without replacing singleton references)."""
        with self._lock:
            self._max_requests = max(1, max_requests)
            self._window_seconds = max(1, window_seconds)
            self._max_concurrent = max(1, max_concurrent_jobs)

    def reset(self) -> None:
        """Clear all recorded request timestamps and active counters."""
        with self._lock:
            self._buckets.clear()
            self._active_jobs = 0

    def acquire(self, client_key: str) -> None:
        """Consume a rate-limit token and reserve a concurrency slot or raise."""
        now = time.monotonic()
        cutoff = now - self._window_seconds

        with self._lock:
            bucket = self._buckets.get(client_key)
            if bucket is None:
                # Evict expired or oldest-idle IP entries to bound memory strictly
                if len(self._buckets) >= _MAX_TRACKED_CLIENTS:
                    expired_keys = [
                        k for k, q in self._buckets.items() if not q or q[-1] <= cutoff
                    ]
                    for exp_key in expired_keys:
                        del self._buckets[exp_key]
                    while len(self._buckets) >= _MAX_TRACKED_CLIENTS:
                        self._buckets.popitem(last=False)

                bucket = deque()
                self._buckets[client_key] = bucket
            else:
                self._buckets.move_to_end(client_key)

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self._max_requests:
                retry_after = int(max(1, bucket[0] + self._window_seconds - now))
                raise RateLimitExceededError(
                    f"Rate limit exceeded ({self._max_requests} requests per {self._window_seconds}s). Please wait before retrying.",
                    retry_after_seconds=retry_after,
                )

            if self._active_jobs >= self._max_concurrent:
                raise ConcurrencyLimitExceededError(
                    "The server is currently handling the maximum number of concurrent AI analyses. Please try again shortly.",
                    retry_after_seconds=5,
                )

            bucket.append(now)
            self._active_jobs += 1

    def release(self) -> None:
        """Release a previously reserved concurrency slot."""
        with self._lock:
            if self._active_jobs > 0:
                self._active_jobs -= 1


_limiter = PublicAPILimiter()


def get_public_api_limiter(settings: Settings) -> PublicAPILimiter:
    """Return the shared limiter synchronized with active Settings."""
    _limiter.configure(
        max_requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
        max_concurrent_jobs=settings.max_concurrent_ai_jobs,
    )
    return _limiter


async def enforce_public_ai_guard(
    request: Request, settings: Settings
) -> AsyncIterator[None]:
    """Async context helper enforcing rate and concurrency limits on public AI routes."""
    if not settings.rate_limit_enabled:
        yield
        return

    limiter = get_public_api_limiter(settings)
    client_ip = extract_client_ip(request)
    limiter.acquire(client_ip)
    try:
        yield
    finally:
        limiter.release()
