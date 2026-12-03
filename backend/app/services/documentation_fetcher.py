"""SSRF-safe HTTP/HTTPS documentation fetcher and format detector."""

from dataclasses import dataclass
import ipaddress
import json
import socket
import sys
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
import urllib3
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util.connection import _set_socket_options
from urllib3.util.timeout import _DEFAULT_TIMEOUT
import yaml

from app.config import Settings
from app.models.api_documentation import DocumentationFormat

_USER_AGENT = "APIForge-AI-DocumentationAgent/1.0 (+https://github.com)"
_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
    }
)
_BLOCKED_CONTENT_PREFIXES: tuple[str, ...] = (
    "image/",
    "video/",
    "audio/",
    "font/",
    "application/pdf",
    "application/zip",
    "application/gzip",
    "application/x-tar",
    "application/x-rar",
    "application/x-7z",
)


class InvalidDocumentationURLError(ValueError):
    """Raised when the documentation URL is malformed or uses a disallowed scheme."""


class BlockedDocumentationDestinationError(PermissionError):
    """Raised when a URL or redirect resolves to a local, private, or reserved IP."""


class DocumentationAccessDeniedError(PermissionError):
    """Raised when the remote documentation host returns HTTP 401 or 403."""


class DocumentationNotFoundError(FileNotFoundError):
    """Raised when the remote documentation URL returns HTTP 404 or 410."""


class DocumentationTooLargeError(ValueError):
    """Raised when the response body exceeds the configured byte limit."""


class UnsupportedDocumentationFormatError(ValueError):
    """Raised when the fetched resource is not HTML or OpenAPI/Swagger JSON/YAML."""


class InvalidOpenAPISpecError(ValueError):
    """Raised when a JSON/YAML OpenAPI or Swagger specification is invalid."""


class DocumentationFetchTimeoutError(TimeoutError):
    """Raised when connecting to or reading from the documentation host times out."""


class DocumentationFetchError(RuntimeError):
    """Raised for general upstream network or HTTP errors."""


@dataclass(frozen=True)
class FetchedDocumentation:
    """Validated, size-bounded documentation payload retrieved from a public host."""

    requested_url: str
    final_url: str
    content_type: str
    documentation_format: DocumentationFormat
    raw_text: str
    parsed_spec: dict[str, Any] | None = None


@dataclass(frozen=True)
class ValidatedPublicURL:
    """Normalized public HTTP(S) URL along with its DNS-pinned public IP addresses."""

    url: str
    hostname: str
    port: int
    pinned_ips: tuple[str, ...]

    @property
    def origin_key(self) -> tuple[str, int]:
        """Normalized `(host, port)` key used for per-hop connection pinning."""
        return (_normalize_host_key(self.hostname), self.port)


def _normalize_host_key(hostname: str) -> str:
    """Normalize DNS hostname or bracketed IP literal for origin lookup."""
    stripped = hostname.strip().strip("[]").lower()
    try:
        return ipaddress.ip_address(stripped).compressed
    except ValueError:
        return stripped


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP address is private, loopback, link-local, or reserved."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped

    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def resolve_and_validate_public_url(raw_url: str) -> ValidatedPublicURL:
    """Validate an HTTP/HTTPS URL, verify all DNS answers are public, and return pinned IPs."""
    url = raw_url.strip()
    if not url:
        raise InvalidDocumentationURLError("API documentation URL is required.")

    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidDocumentationURLError(
            "Only HTTP and HTTPS documentation URLs are permitted."
        )

    if parsed.username or parsed.password:
        raise InvalidDocumentationURLError(
            "Documentation URLs must not contain embedded credentials."
        )

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise InvalidDocumentationURLError("Documentation URL must include a valid host.")

    if (
        hostname in _BLOCKED_HOSTNAMES
        or hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
    ):
        raise BlockedDocumentationDestinationError(
            "Localhost and internal network documentation URLs are blocked."
        )

    port = parsed.port or (443 if scheme == "https" else 80)

    # Reject disallowed IP literals immediately
    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_disallowed_ip(ip_literal):
            raise BlockedDocumentationDestinationError(
                "Private, loopback, and reserved IP destinations are blocked."
            )
        return ValidatedPublicURL(
            url=url,
            hostname=hostname,
            port=port,
            pinned_ips=(ip_literal.compressed,),
        )

    # Resolve DNS once and verify every address belongs to a public IP range
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DocumentationFetchError(
            f"Unable to resolve documentation host '{hostname}'."
        ) from exc

    if not addr_info:
        raise DocumentationFetchError(
            f"No network addresses resolved for host '{hostname}'."
        )

    pinned_ips: list[str] = []
    seen_ips: set[str] = set()
    for _, _, _, _, sockaddr in addr_info:
        resolved_ip_str = sockaddr[0]
        try:
            resolved_ip = ipaddress.ip_address(resolved_ip_str)
        except ValueError:
            continue
        if _is_disallowed_ip(resolved_ip):
            raise BlockedDocumentationDestinationError(
                f"Destination host '{hostname}' resolves to a restricted network address."
            )
        normalized_ip = resolved_ip.compressed
        if normalized_ip not in seen_ips:
            seen_ips.add(normalized_ip)
            pinned_ips.append(normalized_ip)

    if not pinned_ips:
        raise DocumentationFetchError(
            f"No valid IP addresses resolved for host '{hostname}'."
        )

    return ValidatedPublicURL(
        url=url,
        hostname=hostname,
        port=port,
        pinned_ips=tuple(pinned_ips),
    )


def validate_public_http_url(raw_url: str) -> str:
    """Validate an HTTP/HTTPS URL and block loopback, private, and reserved targets."""
    return resolve_and_validate_public_url(raw_url).url


def _connect_pinned_ip_socket(
    pinned_ips: tuple[str, ...],
    port: int,
    timeout: Any = _DEFAULT_TIMEOUT,
    source_address: tuple[str, int] | None = None,
    socket_options: Any = None,
) -> socket.socket:
    """Connect directly to an already-validated public IP without performing another DNS lookup."""
    if not pinned_ips:
        raise BlockedDocumentationDestinationError(
            "No pre-validated public IP addresses are available for connection."
        )

    last_err: OSError | None = None
    for ip_str in pinned_ips:
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise BlockedDocumentationDestinationError(
                "Invalid pinned IP address encountered before connecting."
            ) from exc

        # Defense in depth: verify the target IP again right before opening the socket.
        if _is_disallowed_ip(ip_obj):
            raise BlockedDocumentationDestinationError(
                "Refusing socket connection to a private, loopback, or reserved IP address."
            )

        if ip_obj.version == 4:
            af = socket.AF_INET
            sockaddr: tuple[Any, ...] = (ip_obj.compressed, port)
        else:
            af = socket.AF_INET6
            sockaddr = (ip_obj.compressed, port, 0, 0)

        sock: socket.socket | None = None
        try:
            sock = socket.socket(af, socket.SOCK_STREAM, socket.IPPROTO_TCP)
            if socket_options:
                _set_socket_options(sock, socket_options)
            if timeout is not _DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_err = exc
            if sock is not None:
                sock.close()

    if last_err is not None:
        raise last_err
    raise OSError("Unable to connect to any pre-validated public IP address.")


def _open_pinned_connection_socket(
    conn: urllib3.connection.HTTPConnection,
    default_port: int,
    pinned_ips_by_origin: dict[tuple[str, int], tuple[str, ...]],
) -> socket.socket:
    """Establish a urllib3 connection socket pinned to the hop's validated IP list."""
    port = int(conn.port or default_port)
    host_key = (_normalize_host_key(conn.host), port)
    pinned_ips = pinned_ips_by_origin.get(host_key)
    if not pinned_ips:
        raise BlockedDocumentationDestinationError(
            f"Refusing connection to unvalidated destination '{conn.host}:{port}'."
        )

    try:
        sock = _connect_pinned_ip_socket(
            pinned_ips=pinned_ips,
            port=port,
            timeout=conn.timeout,
            source_address=conn.source_address,
            socket_options=conn.socket_options,
        )
    except BlockedDocumentationDestinationError:
        # Must re-raise before OSError because PermissionError is a subclass of OSError.
        raise
    except TimeoutError as exc:
        raise ConnectTimeoutError(
            conn,
            f"Connection to {conn.host} timed out. (connect timeout={conn.timeout})",
        ) from exc
    except OSError as exc:
        raise NewConnectionError(
            conn, f"Failed to establish a new connection: {exc}"
        ) from exc

    sys.audit("http.client.connect", conn, conn.host, conn.port)
    return sock


class _PinnedIPHTTPAdapter(HTTPAdapter):
    """HTTPAdapter that eliminates DNS-rebinding TOCTOU by pinning socket IPs per hop."""

    def __init__(
        self,
        pinned_ips_by_origin: dict[tuple[str, int], tuple[str, ...]],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        self._pinned_ips_by_origin = pinned_ips_by_origin
        super().__init__(*args, **kwargs)

    def init_poolmanager(
        self,
        connections: int,
        maxsize: int,
        block: bool = False,
        **pool_kwargs: Any,
    ) -> None:
        pinned_lookup = self._pinned_ips_by_origin

        class _PinnedHTTPConnection(urllib3.connection.HTTPConnection):
            def _new_conn(self) -> socket.socket:
                return _open_pinned_connection_socket(self, 80, pinned_lookup)

        class _PinnedHTTPSConnection(urllib3.connection.HTTPSConnection):
            def _new_conn(self) -> socket.socket:
                return _open_pinned_connection_socket(self, 443, pinned_lookup)

        class _PinnedHTTPConnectionPool(urllib3.connectionpool.HTTPConnectionPool):
            ConnectionCls = _PinnedHTTPConnection

        class _PinnedHTTPSConnectionPool(urllib3.connectionpool.HTTPSConnectionPool):
            ConnectionCls = _PinnedHTTPSConnection

        self._pool_connections = connections
        self._pool_maxsize = maxsize
        self._pool_block = block
        self.poolmanager = urllib3.poolmanager.PoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            **pool_kwargs,
        )
        self.poolmanager.pool_classes_by_scheme = {
            "http": _PinnedHTTPConnectionPool,
            "https": _PinnedHTTPSConnectionPool,
        }


def _detect_format(
    url: str, content_type: str, text: str
) -> tuple[DocumentationFormat, dict[str, Any] | None]:
    """Identify HTML vs OpenAPI/Swagger JSON/YAML from content type and payload."""
    ct_lower = content_type.lower()
    stripped = text.lstrip()
    url_lower = urlparse(url).path.lower()

    looks_like_json = (
        "json" in ct_lower
        or stripped.startswith("{")
        or url_lower.endswith(".json")
    )
    if looks_like_json and not stripped.startswith("<"):
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError as exc:
            if "json" in ct_lower or url_lower.endswith(".json"):
                raise InvalidOpenAPISpecError(
                    f"Documentation returned invalid JSON: {exc.msg}."
                ) from exc
        else:
            if not isinstance(loaded, dict):
                raise UnsupportedDocumentationFormatError(
                    "JSON payload is not a valid OpenAPI or Swagger object."
                )
            if "openapi" in loaded:
                return "openapi_json", loaded
            if "swagger" in loaded:
                return "swagger_json", loaded
            raise UnsupportedDocumentationFormatError(
                "JSON document does not contain an 'openapi' or 'swagger' specification key."
            )

    looks_like_html = (
        "text/html" in ct_lower
        or "application/xhtml+xml" in ct_lower
        or stripped[:40].lower().startswith(("<!doctype html", "<html"))
    )
    if looks_like_html:
        return "html", None

    looks_like_yaml = (
        "yaml" in ct_lower
        or url_lower.endswith((".yaml", ".yml"))
        or stripped.startswith(("openapi:", "swagger:", "---"))
        or "\nopenapi:" in text[:500]
        or "\nswagger:" in text[:500]
    )
    if looks_like_yaml:
        try:
            loaded = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise InvalidOpenAPISpecError(
                f"Documentation returned invalid YAML: {exc}"
            ) from exc

        if not isinstance(loaded, dict):
            raise UnsupportedDocumentationFormatError(
                "YAML payload is not a valid OpenAPI or Swagger specification."
            )
        if "openapi" in loaded:
            return "openapi_yaml", loaded
        if "swagger" in loaded:
            return "swagger_yaml", loaded
        raise UnsupportedDocumentationFormatError(
            "YAML document does not contain an 'openapi' or 'swagger' specification key."
        )

    raise UnsupportedDocumentationFormatError(
        "Unsupported documentation format. Provide an HTML documentation page or OpenAPI/Swagger JSON/YAML specification."
    )


def fetch_documentation(raw_url: str, settings: Settings) -> FetchedDocumentation:
    """Safely fetch external API documentation with SSRF, DNS-pinning, redirect, and size controls."""
    validated_target = resolve_and_validate_public_url(raw_url)
    current_url = validated_target.url
    visited_urls: set[str] = set()

    pinned_ips_by_origin: dict[tuple[str, int], tuple[str, ...]] = {}
    adapter = _PinnedIPHTTPAdapter(pinned_ips_by_origin=pinned_ips_by_origin, max_retries=0)

    session = requests.Session()
    session.trust_env = False
    session.proxies = {}
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/json, application/yaml, text/yaml, text/html, text/plain;q=0.8",
    }

    try:
        response: requests.Response | None = None
        for _ in range(settings.doc_max_redirects + 1):
            if current_url in visited_urls:
                raise DocumentationFetchError("Redirect loop detected while fetching documentation.")
            visited_urls.add(current_url)

            # Pin only the currently validated hop's IP addresses and clear pooled sockets.
            adapter.poolmanager.clear()
            pinned_ips_by_origin.clear()
            pinned_ips_by_origin[validated_target.origin_key] = validated_target.pinned_ips

            try:
                resp = session.get(
                    current_url,
                    headers=headers,
                    timeout=(5, settings.doc_fetch_timeout_seconds),
                    allow_redirects=False,
                    stream=True,
                )
            except BlockedDocumentationDestinationError:
                raise
            except requests.Timeout as exc:
                raise DocumentationFetchTimeoutError(
                    f"Timed out after {settings.doc_fetch_timeout_seconds}s while fetching documentation."
                ) from exc
            except requests.RequestException as exc:
                raise DocumentationFetchError(
                    f"Failed to connect to documentation URL: {exc}"
                ) from exc

            if resp.is_redirect or resp.is_permanent_redirect or (
                300 <= resp.status_code < 400 and "location" in resp.headers
            ):
                location = resp.headers.get("location", "").strip()
                resp.close()
                if not location:
                    raise DocumentationFetchError("Redirect response missing Location header.")
                next_url = urljoin(current_url, location)
                validated_target = resolve_and_validate_public_url(next_url)
                current_url = validated_target.url
                continue

            response = resp
            break

        if response is None:
            raise DocumentationFetchError(
                f"Exceeded maximum redirect limit ({settings.doc_max_redirects})."
            )

        try:
            if response.status_code in (401, 403):
                raise DocumentationAccessDeniedError(
                    f"Access denied by documentation server (HTTP {response.status_code})."
                )
            if response.status_code in (404, 410):
                raise DocumentationNotFoundError(
                    f"Documentation page was not found (HTTP {response.status_code})."
                )
            if response.status_code >= 400:
                raise DocumentationFetchError(
                    f"Documentation server returned HTTP {response.status_code}."
                )

            content_type = response.headers.get("Content-Type", "")
            ct_lower = content_type.lower()
            if any(ct_lower.startswith(prefix) for prefix in _BLOCKED_CONTENT_PREFIXES):
                raise UnsupportedDocumentationFormatError(
                    f"Unsupported binary or media content type: {content_type.split(';')[0]}."
                )

            content_length = response.headers.get("Content-Length")
            if content_length and content_length.isdigit():
                if int(content_length) > settings.doc_max_response_bytes:
                    raise DocumentationTooLargeError(
                        f"Documentation response exceeds maximum allowed size of {settings.doc_max_response_bytes} bytes."
                    )

            chunks: list[bytes] = []
            total_bytes = 0
            for chunk in response.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total_bytes += len(chunk)
                if total_bytes > settings.doc_max_response_bytes:
                    raise DocumentationTooLargeError(
                        f"Documentation response exceeds maximum allowed size of {settings.doc_max_response_bytes} bytes."
                    )
                chunks.append(chunk)

            raw_bytes = b"".join(chunks)
            if b"\x00" in raw_bytes[:4096]:
                raise UnsupportedDocumentationFormatError(
                    "Binary response payloads are not supported."
                )

            encoding = response.encoding or "utf-8"
            raw_text = raw_bytes.decode(encoding, errors="replace")
            doc_format, parsed_spec = _detect_format(current_url, content_type, raw_text)

            return FetchedDocumentation(
                requested_url=raw_url.strip(),
                final_url=current_url,
                content_type=content_type,
                documentation_format=doc_format,
                raw_text=raw_text,
                parsed_spec=parsed_spec,
            )
        finally:
            response.close()
    finally:
        session.close()
