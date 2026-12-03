"""SSRF and DNS-rebinding security regression tests for documentation_fetcher."""

from contextlib import contextmanager
import io
import socket
import ssl
import sys
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

import requests
import urllib3
from urllib3.exceptions import ConnectTimeoutError

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings
from app.services.documentation_fetcher import (
    BlockedDocumentationDestinationError,
    DocumentationFetchTimeoutError,
    DocumentationTooLargeError,
    _connect_pinned_ip_socket,
    fetch_documentation,
    resolve_and_validate_public_url,
    validate_public_http_url,
)


def _fake_addrinfo(ip: str, port: int = 443) -> list[tuple]:
    """Build a socket.getaddrinfo result tuple for an IPv4 or IPv6 address."""
    if ":" in ip:
        return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port, 0, 0))]
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port))]


class _FakeTCPSocket:
    """Minimal TCP socket double recording peer addresses and returning pre-canned HTTP bytes."""

    def __init__(
        self,
        raw_response: bytes,
        recorded_connects: list[tuple[str, int]],
        af: int,
        raise_timeout: bool = False,
    ) -> None:
        self._stream = io.BytesIO(raw_response)
        self._recorded_connects = recorded_connects
        self.family = af
        self._raise_timeout = raise_timeout
        self.timeout_value = None
        self.closed = False

    def setsockopt(self, *args, **kwargs) -> None:
        return None

    def settimeout(self, timeout) -> None:
        self.timeout_value = timeout

    def gettimeout(self):
        return self.timeout_value

    def bind(self, source_address) -> None:
        return None

    def connect(self, sockaddr) -> None:
        self._recorded_connects.append((sockaddr[0], sockaddr[1]))
        if self._raise_timeout:
            raise TimeoutError("simulated connect timeout")

    def sendall(self, data: bytes) -> None:
        return None

    def send(self, data: bytes) -> int:
        return len(data)

    def recv(self, bufsize: int) -> bytes:
        return self._stream.read(bufsize)

    def recv_into(self, buffer, nbytes: int = 0) -> int:
        size = nbytes or len(buffer)
        chunk = self._stream.read(size)
        buffer[: len(chunk)] = chunk
        return len(chunk)

    def makefile(self, mode: str = "rb", buffering: int = -1):
        return io.BufferedReader(self._stream)

    def close(self) -> None:
        self.closed = True


class TestDocumentationFetcherSecurity(unittest.TestCase):
    """Verify SSRF validation, DNS pinning, redirect safety, TLS integrity, and bounds."""

    def setUp(self) -> None:
        self.settings = Settings(
            doc_fetch_timeout_seconds=5,
            doc_max_response_bytes=10240,
            doc_max_redirects=3,
        )

    def test_public_ip_resolution_allowed_and_pinned(self) -> None:
        """Public hostnames resolve once, validate cleanly, and return pinned public IPs."""
        with patch(
            "app.services.documentation_fetcher.socket.getaddrinfo",
            return_value=_fake_addrinfo("93.184.216.34", 443),
        ) as mock_gai:
            validated = resolve_and_validate_public_url("https://api.example.com/openapi.json")
            self.assertEqual(validated.url, "https://api.example.com/openapi.json")
            self.assertEqual(validated.hostname, "api.example.com")
            self.assertEqual(validated.port, 443)
            self.assertEqual(validated.pinned_ips, ("93.184.216.34",))
            self.assertEqual(validate_public_http_url("https://api.example.com/openapi.json"), validated.url)
            self.assertEqual(mock_gai.call_count, 2)

    def test_dns_rebinding_between_validation_and_connect_cannot_reach_private_ip(self) -> None:
        """Simulated DNS rebinding to 127.0.0.1 after validation cannot alter the connected IP."""
        connect_calls: list[tuple[str, int]] = []
        body = b'{"openapi":"3.0.0","info":{"title":"Ok"}}'
        raw_http = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            + f"Content-Length: {len(body)}\r\n".encode("ascii")
            + b"Connection: close\r\n\r\n"
            + body
        )

        # First lookup (inside resolve_and_validate_public_url) returns public IP;
        # any subsequent DNS lookup would return loopback 127.0.0.1 (rebinding attack).
        dns_sequence = [
            _fake_addrinfo("93.184.216.34", 80),
            _fake_addrinfo("127.0.0.1", 80),
        ]

        def fake_getaddrinfo(*args, **kwargs):
            return dns_sequence.pop(0) if dns_sequence else _fake_addrinfo("127.0.0.1", 80)

        def fake_socket(af, socktype, proto=0):
            return _FakeTCPSocket(raw_http, connect_calls, af)

        with (
            patch("app.services.documentation_fetcher.socket.getaddrinfo", side_effect=fake_getaddrinfo) as mock_gai,
            patch("app.services.documentation_fetcher.socket.socket", side_effect=fake_socket),
        ):
            fetched = fetch_documentation("http://rebind.example.com/openapi.json", self.settings)

        # Socket connected ONLY to the originally validated public IP, and DNS was called ONLY once.
        self.assertEqual(connect_calls, [("93.184.216.34", 80)])
        self.assertEqual(mock_gai.call_count, 1)
        self.assertEqual(fetched.documentation_format, "openapi_json")

        # Defense in depth: direct pinned socket helper refuses private IPs even if passed directly.
        with self.assertRaises(BlockedDocumentationDestinationError):
            _connect_pinned_ip_socket(("127.0.0.1",), 80)

    def test_loopback_targets_rejected(self) -> None:
        """Loopback hostnames and IPs are blocked before any socket connection."""
        for target in (
            "http://localhost/docs",
            "http://sub.localhost/docs",
            "http://127.0.0.1/docs",
            "http://127.0.0.254:8080/openapi.json",
            "http://[::1]/openapi.json",
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation(target, self.settings)

    def test_private_and_ipv4_mapped_ips_rejected(self) -> None:
        """Private RFC1918 and IPv4-mapped IPv6 targets are blocked."""
        for target in (
            "http://10.0.0.1/spec.json",
            "http://172.16.5.4/spec.json",
            "http://192.168.1.10/spec.json",
            "http://[::ffff:127.0.0.1]/spec.json",
            "http://[::ffff:10.0.0.5]/spec.json",
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation(target, self.settings)

    def test_cloud_metadata_destinations_rejected(self) -> None:
        """Link-local cloud metadata IP and hostname targets are blocked."""
        for target in (
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://metadata/computeMetadata/v1/",
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation(target, self.settings)

    def test_redirect_to_localhost_rejected(self) -> None:
        """A redirect pointing to localhost must fail on hop 2 without connecting."""
        connect_calls: list[tuple[str, int]] = []
        redirect_http = (
            b"HTTP/1.1 302 Found\r\n"
            b"Location: http://127.0.0.1:8000/internal\r\n"
            b"Content-Length: 0\r\n"
            b"Connection: close\r\n\r\n"
        )

        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _FakeTCPSocket(redirect_http, connect_calls, af),
            ),
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation("http://public.example.com/docs", self.settings)

        self.assertEqual(connect_calls, [("93.184.216.34", 80)])

    def test_redirect_to_private_ip_rejected(self) -> None:
        """A redirect pointing directly to a private RFC1918 IP must be blocked."""
        connect_calls: list[tuple[str, int]] = []
        redirect_http = (
            b"HTTP/1.1 301 Moved Permanently\r\n"
            b"Location: http://10.10.0.5/secret.json\r\n"
            b"Content-Length: 0\r\n"
            b"Connection: close\r\n\r\n"
        )

        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _FakeTCPSocket(redirect_http, connect_calls, af),
            ),
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation("http://public.example.com/docs", self.settings)

        self.assertEqual(connect_calls, [("93.184.216.34", 80)])

    def test_redirect_to_hostname_resolving_to_private_ip_rejected(self) -> None:
        """A redirect to another domain resolving to a private IP is re-validated and blocked."""
        connect_calls: list[tuple[str, int]] = []
        redirect_http = (
            b"HTTP/1.1 302 Found\r\n"
            b"Location: https://internal-hop.example.net/admin\r\n"
            b"Content-Length: 0\r\n"
            b"Connection: close\r\n\r\n"
        )

        def fake_getaddrinfo(host, port, *args, **kwargs):
            if host == "public.example.com":
                return _fake_addrinfo("93.184.216.34", 80)
            if host == "internal-hop.example.net":
                return _fake_addrinfo("192.168.50.10", 443)
            raise AssertionError(f"Unexpected DNS lookup for {host}")

        with (
            patch("app.services.documentation_fetcher.socket.getaddrinfo", side_effect=fake_getaddrinfo),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _FakeTCPSocket(redirect_http, connect_calls, af),
            ),
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation("http://public.example.com/docs", self.settings)

        self.assertEqual(connect_calls, [("93.184.216.34", 80)])

    def test_https_sni_host_header_and_tls_verification_preserved(self) -> None:
        """Pinned HTTPS transport preserves Host header, TLS SNI server_hostname, and cert verification."""
        captured: dict[str, object] = {}
        connect_calls: list[tuple[str, int]] = []
        body = b'{"openapi":"3.0.1","info":{"title":"Ok"}}'
        raw_https = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            + f"Content-Length: {len(body)}\r\n".encode("ascii")
            + b"Connection: close\r\n\r\n"
            + body
        )

        class _CaptureSocket(_FakeTCPSocket):
            def sendall(self, data: bytes) -> None:
                captured["request_bytes"] = data

        def fake_wrap_socket(sock, **kwargs):
            captured["server_hostname"] = kwargs.get("server_hostname")
            captured["cert_reqs"] = urllib3.util.ssl_.resolve_cert_reqs(kwargs.get("cert_reqs"))
            captured["assert_hostname"] = kwargs.get("assert_hostname")
            captured["ca_certs"] = kwargs.get("ca_certs")
            sock.selected_alpn_protocol = lambda: None
            return sock, True

        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 443),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _CaptureSocket(raw_https, connect_calls, af),
            ),
            patch(
                "urllib3.connection._ssl_wrap_socket_and_match_hostname",
                side_effect=fake_wrap_socket,
            ),
        ):
            fetched = fetch_documentation("https://docs.vendor.example/openapi.json", self.settings)

        self.assertEqual(connect_calls, [("93.184.216.34", 443)])
        self.assertEqual(captured.get("server_hostname"), "docs.vendor.example")
        self.assertEqual(captured.get("cert_reqs"), ssl.CERT_REQUIRED)
        self.assertNotEqual(captured.get("assert_hostname"), False)
        self.assertTrue(captured.get("ca_certs"))
        request_text = captured["request_bytes"].decode("ascii", errors="replace")
        self.assertIn("Host: docs.vendor.example", request_text)
        self.assertEqual(fetched.documentation_format, "openapi_json")

    def test_timeout_and_response_size_limits_preserved(self) -> None:
        """Timeout and response-size enforcement continue working with pinned transport."""
        connect_calls: list[tuple[str, int]] = []

        # 1. Timeout handling
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _FakeTCPSocket(
                    b"", connect_calls, af, raise_timeout=True
                ),
            ),
        ):
            with self.assertRaises(DocumentationFetchTimeoutError):
                fetch_documentation("http://slow.example.com/openapi.json", self.settings)

        # 2. Size limit handling (> doc_max_response_bytes=10240)
        oversized_body = b"{" + b"a" * 10500 + b"}"
        oversized_http = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            + f"Content-Length: {len(oversized_body)}\r\n".encode("ascii")
            + b"Connection: close\r\n\r\n"
            + oversized_body
        )
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _FakeTCPSocket(oversized_http, connect_calls, af),
            ),
        ):
            with self.assertRaises(DocumentationTooLargeError):
                fetch_documentation("http://large.example.com/openapi.json", self.settings)


if __name__ == "__main__":
    unittest.main()
