"""Deterministic offline regression test suite for Milestone 3: Documentation Analysis."""

import io
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from google.genai.errors import APIError
from pydantic import SecretStr

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.documentation_agent import (
    _GeminiDocumentationPayload,
    analyze_documentation_with_gemini,
    run_documentation_analysis,
)
from app.agents.repository_agent import GeminiAnalysisError, GeminiConfigurationError
from app.config import Settings
from app.main import app
from app.models.api_documentation import (
    APIAuthenticationScheme,
    APIEndpoint,
    APIParameter,
    DocumentationAnalysisResponse,
    RecommendedEndpoint,
)
from app.services.documentation_fetcher import (
    BlockedDocumentationDestinationError,
    DocumentationAccessDeniedError,
    DocumentationFetchError,
    DocumentationFetchTimeoutError,
    DocumentationNotFoundError,
    DocumentationTooLargeError,
    InvalidDocumentationURLError,
    InvalidOpenAPISpecError,
    UnsupportedDocumentationFormatError,
    fetch_documentation,
    validate_public_http_url,
)
from app.services.documentation_parser import parse_html_documentation
from app.services.openapi_parser import ParsedDocumentation, parse_openapi_specification


def _fake_addrinfo(ip: str, port: int = 80) -> list[tuple]:
    if ":" in ip:
        return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port, 0, 0))]
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port))]


class _MockHTTPStreamSocket:
    """In-memory TCP socket stub returning raw HTTP response bytes."""

    def __init__(self, raw_http: bytes, af: int, raise_timeout: bool = False) -> None:
        self._buf = io.BytesIO(raw_http)
        self.family = af
        self._raise_timeout = raise_timeout
        self._timeout = None

    def setsockopt(self, *args, **kwargs) -> None:
        return None

    def settimeout(self, timeout) -> None:
        self._timeout = timeout

    def gettimeout(self):
        return self._timeout

    def bind(self, addr) -> None:
        return None

    def connect(self, sockaddr) -> None:
        if self._raise_timeout:
            raise TimeoutError("simulated timeout")

    def sendall(self, data: bytes) -> None:
        return None

    def recv(self, bufsize: int) -> bytes:
        return self._buf.read(bufsize)

    def recv_into(self, buffer, nbytes: int = 0) -> int:
        size = nbytes or len(buffer)
        chunk = self._buf.read(size)
        buffer[: len(chunk)] = chunk
        return len(chunk)

    def makefile(self, mode: str = "rb", buffering: int = -1):
        return io.BufferedReader(self._buf)

    def close(self) -> None:
        return None


def _http_response_bytes(
    status: str = "200 OK",
    content_type: str = "application/json",
    body: bytes = b"",
    extra_headers: str = "",
) -> bytes:
    header = (
        f"HTTP/1.1 {status}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"{extra_headers}"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    return header + body


def _sample_parsed_doc() -> ParsedDocumentation:
    return ParsedDocumentation(
        documentation_url="https://api.example.com/openapi.json",
        api_title="Sample Orders API",
        api_description="",
        api_version="1.0.0",
        documentation_format="openapi_json",
        base_urls=["https://api.example.com/v1"],
        authentication=[
            APIAuthenticationScheme(
                name="BearerAuth", scheme_type="http/bearer", location="header"
            )
        ],
        endpoints=[
            APIEndpoint(
                path="/orders",
                method="GET",
                summary="List orders",
                parameters=[
                    APIParameter(
                        name="limit",
                        location="query",
                        required=False,
                        schema_type="integer",
                    )
                ],
                extraction_confidence="high",
            ),
            APIEndpoint(
                path="/orders/{orderId}",
                method="GET",
                summary="Get order by ID",
                parameters=[
                    APIParameter(
                        name="orderId",
                        location="path",
                        required=True,
                        schema_type="string",
                    )
                ],
                extraction_confidence="high",
            ),
        ],
        extracted_text='{"endpoints": ["/orders", "/orders/{orderId}"]}',
        extraction_warnings=[],
    )


class TestDocumentationURLValidationAndFetching(unittest.TestCase):
    """A. Documentation URL validation, SSRF rules, redirects, HTTP errors, and size caps."""

    def setUp(self) -> None:
        self.settings = Settings(
            doc_fetch_timeout_seconds=5,
            doc_max_response_bytes=10240,
            doc_max_redirects=2,
        )

    def test_valid_public_url_and_yaml_json_fetch(self):
        yaml_body = b"openapi: '3.0.3'\ninfo:\n  title: Test YAML\npaths:\n  /ping:\n    get:\n      responses:\n        '200':\n          description: ok\n"
        raw = _http_response_bytes("200 OK", "application/yaml", yaml_body)

        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(raw, af),
            ),
        ):
            self.assertEqual(
                validate_public_http_url("  http://docs.example.com/api.yaml  "),
                "http://docs.example.com/api.yaml",
            )
            fetched = fetch_documentation("http://docs.example.com/api.yaml", self.settings)

        self.assertEqual(fetched.documentation_format, "openapi_yaml")
        self.assertEqual(fetched.parsed_spec["info"]["title"], "Test YAML")

    def test_invalid_urls_schemes_credentials_and_dns_errors(self):
        for bad_url in ("", "   ", "not-a-url", "http://", "ftp://example.com/spec.json", "file:///etc/passwd", "https://user:pass@example.com/spec.json"):
            with self.subTest(bad_url=bad_url):
                with self.assertRaises(InvalidDocumentationURLError):
                    validate_public_http_url(bad_url)

        with patch(
            "app.services.documentation_fetcher.socket.getaddrinfo",
            side_effect=socket.gaierror("NXDOMAIN"),
        ):
            with self.assertRaises(DocumentationFetchError):
                validate_public_http_url("https://nonexistent.invalid/openapi.json")

    def test_private_loopback_and_metadata_ips_blocked(self):
        for blocked in (
            "http://localhost/spec.json",
            "http://127.0.0.1/spec.json",
            "http://[::1]/spec.json",
            "http://10.20.30.40/spec.json",
            "http://192.168.1.50/spec.json",
            "http://172.16.0.1/spec.json",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/",
        ):
            with self.subTest(blocked=blocked):
                with self.assertRaises(BlockedDocumentationDestinationError):
                    validate_public_http_url(blocked)

    def test_redirect_limits_loops_missing_location_and_blocked_target(self):
        # Redirect loop detection
        redirect_self = _http_response_bytes(
            "302 Found",
            "text/plain",
            b"",
            "Location: http://docs.example.com/spec.json\r\n",
        )
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(redirect_self, af),
            ),
        ):
            with self.assertRaises(DocumentationFetchError) as ctx:
                fetch_documentation("http://docs.example.com/spec.json", self.settings)
            self.assertIn("Redirect loop", str(ctx.exception))

        # Exceed max redirects (doc_max_redirects=2 -> 3 hops still redirecting)
        hop_responses = [
            _http_response_bytes("302 Found", "text/plain", b"", f"Location: http://docs.example.com/h{i}\r\n")
            for i in range(1, 5)
        ]
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(hop_responses.pop(0), af),
            ),
        ):
            with self.assertRaises(DocumentationFetchError) as ctx:
                fetch_documentation("http://docs.example.com/h0", self.settings)
            self.assertIn("maximum redirect limit", str(ctx.exception))

        # Redirect to loopback blocked
        redirect_local = _http_response_bytes(
            "302 Found", "text/plain", b"", "Location: http://127.0.0.1/secret\r\n"
        )
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(redirect_local, af),
            ),
        ):
            with self.assertRaises(BlockedDocumentationDestinationError):
                fetch_documentation("http://docs.example.com/spec.json", self.settings)

    def test_http_errors_empty_unsupported_format_timeout_and_size_limit(self):
        cases = [
            (_http_response_bytes("403 Forbidden", "text/plain", b"denied"), DocumentationAccessDeniedError),
            (_http_response_bytes("404 Not Found", "text/plain", b"missing"), DocumentationNotFoundError),
            (_http_response_bytes("500 Internal Server Error", "text/plain", b"boom"), DocumentationFetchError),
            (_http_response_bytes("200 OK", "image/png", b"\x89PNG"), UnsupportedDocumentationFormatError),
            (_http_response_bytes("200 OK", "text/plain", b""), UnsupportedDocumentationFormatError),
            (_http_response_bytes("200 OK", "application/json", b'{"not_openapi": true}'), UnsupportedDocumentationFormatError),
            (_http_response_bytes("200 OK", "application/json", b"{broken json"), InvalidOpenAPISpecError),
        ]
        for raw, expected_exc in cases:
            with (
                patch(
                    "app.services.documentation_fetcher.socket.getaddrinfo",
                    return_value=_fake_addrinfo("93.184.216.34", 80),
                ),
                patch(
                    "app.services.documentation_fetcher.socket.socket",
                    side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(raw, af),
                ),
            ):
                with self.assertRaises(expected_exc):
                    fetch_documentation("http://docs.example.com/doc", self.settings)

        # Timeout
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(b"", af, raise_timeout=True),
            ),
        ):
            with self.assertRaises(DocumentationFetchTimeoutError):
                fetch_documentation("http://docs.example.com/doc", self.settings)

        # Size limit
        too_big = _http_response_bytes("200 OK", "text/html", b"<html>" + b"a" * 10500 + b"</html>")
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(too_big, af),
            ),
        ):
            with self.assertRaises(DocumentationTooLargeError):
                fetch_documentation("http://docs.example.com/doc", self.settings)


class TestOpenAPISpecParsing(unittest.TestCase):
    """B. OpenAPI 3.0, OpenAPI 3.1, Swagger 2.0, $ref rules, limits, and invalid specs."""

    def test_openapi_30_parsing_refs_params_body_responses(self):
        spec = {
            "openapi": "3.0.3",
            "info": {"title": "Pet API", "version": "1.2.0", "description": "Manage pets"},
            "servers": [{"url": "https://{env}.pets.example/v1", "variables": {"env": {"default": "api"}}}],
            "components": {
                "securitySchemes": {
                    "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"}
                },
                "schemas": {
                    "Pet": {
                        "type": "object",
                        "required": ["name"],
                        "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
                    },
                    "CircularNode": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "next": {"$ref": "#/components/schemas/CircularNode"},
                        },
                    },
                },
            },
            "security": [{"ApiKeyAuth": []}],
            "paths": {
                "/pets": {
                    "get": {
                        "summary": "List pets",
                        "parameters": [
                            {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer"}}
                        ],
                        "responses": {
                            "200": {
                                "description": "Success",
                                "content": {
                                    "application/json": {
                                        "schema": {"type": "array", "items": {"$ref": "#/components/schemas/Pet"}},
                                        "example": [{"id": 1, "name": "Rex"}],
                                    }
                                },
                            }
                        },
                    },
                    "post": {
                        "summary": "Create pet",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Pet"}
                                }
                            },
                        },
                        "responses": {
                            "201": {
                                "description": "Created",
                                "content": {
                                    "application/json": {
                                        "schema": {"$ref": "#/components/schemas/CircularNode"}
                                    }
                                },
                            },
                            "400": {
                                "description": "External schema ignored",
                                "content": {
                                    "application/json": {
                                        "schema": {"$ref": "https://evil.example.com/error.json"}
                                    }
                                },
                            },
                        },
                    },
                }
            },
        }

        parsed = parse_openapi_specification(spec, "https://api.pets.example/openapi.json", "openapi_json")
        self.assertEqual(parsed.api_title, "Pet API")
        self.assertEqual(parsed.base_urls, ["https://api.pets.example/v1"])
        self.assertEqual(len(parsed.authentication), 1)
        self.assertEqual(len(parsed.endpoints), 2)

        get_ep, post_ep = parsed.endpoints
        self.assertEqual((get_ep.method, get_ep.path), ("GET", "/pets"))
        self.assertEqual(get_ep.parameters[0].name, "limit")
        self.assertIn("name*: string", get_ep.responses[0].schema_summary or "")
        self.assertTrue(get_ep.authentication_required)

        self.assertEqual((post_ep.method, post_ep.path), ("POST", "/pets"))
        self.assertIsNotNone(post_ep.request_body)
        self.assertIn("name*: string", post_ep.request_body.schema_summary)
        self.assertIn("recursive(CircularNode)", post_ep.responses[0].schema_summary or "")
        self.assertTrue(any("External $ref references were ignored" in w for w in parsed.extraction_warnings))

    def test_openapi_31_and_swagger_20_and_limits_and_empty_paths(self):
        openapi_31 = {
            "openapi": "3.1.0",
            "info": {"title": "v31 API", "version": "3.1"},
            "paths": {
                "/items/{id}": {
                    "parameters": [{"name": "id", "in": "path", "schema": {"type": "string"}}],
                    "patch": {
                        "summary": "Update item",
                        "responses": {
                            "200": {
                                "description": "OK",
                                "content": {
                                    "application/json": {
                                        "schema": {"type": ["string", "null"]}
                                    }
                                },
                            }
                        },
                    },
                }
            },
        }
        p31 = parse_openapi_specification(openapi_31, "https://example.com/31.json", "openapi_json")
        self.assertEqual(p31.endpoints[0].method, "PATCH")
        self.assertTrue(p31.endpoints[0].parameters[0].required)
        self.assertEqual(p31.endpoints[0].responses[0].schema_summary, "string|null")

        swagger_20 = {
            "swagger": "2.0",
            "info": {"title": "Legacy Swagger", "version": "2.0.1"},
            "host": "legacy.example.com",
            "basePath": "/v2",
            "schemes": ["https"],
            "paths": {
                "/users": {
                    "post": {
                        "parameters": [
                            {"name": "body", "in": "body", "required": True, "schema": {"type": "object"}}
                        ],
                        "responses": {"200": {"description": "OK", "schema": {"type": "object"}}},
                    },
                    "delete": {"responses": {"204": {"description": "Deleted"}}},
                },
                "/extra": {
                    "get": {"responses": {"200": {"description": "OK"}}},
                },
            },
        }
        p20 = parse_openapi_specification(
            swagger_20, "https://legacy.example.com/swagger.json", "swagger_json", max_endpoints=2
        )
        self.assertEqual(p20.base_urls, ["https://legacy.example.com/v2"])
        self.assertEqual(len(p20.endpoints), 2)
        self.assertIsNotNone(p20.endpoints[0].request_body)
        self.assertTrue(any("exceeded the endpoint cap" in w for w in p20.extraction_warnings))

        empty_paths = {"openapi": "3.0.0", "info": {"title": "Empty"}, "paths": {}}
        pe = parse_openapi_specification(empty_paths, "https://example.com/empty.json", "openapi_json")
        self.assertEqual(pe.endpoints, [])

    def test_invalid_specifications_raise_error(self):
        bad_specs = [
            {"openapi": "2.0", "info": {"title": "Bad"}, "paths": {}},
            {"swagger": "1.2", "info": {"title": "Old"}, "paths": {}},
            {"info": {"title": "No version"}, "paths": {}},
            {"openapi": "3.0.0", "info": {"title": "Missing paths"}},
        ]
        for spec in bad_specs:
            with self.assertRaises(InvalidOpenAPISpecError):
                parse_openapi_specification(spec, "https://example.com/bad.json", "openapi_json")


class TestHTMLDocumentationParsing(unittest.TestCase):
    """C. HTML endpoint extraction, methods, parameters, malformed HTML, and caps."""

    def test_html_endpoint_method_param_and_auth_extraction(self):
        html = """
        <html>
          <head><title>Ignored Header Title</title></head>
          <body>
            <nav><a>Home</a> GET /ignored-nav-endpoint</nav>
            <div class="cookie-banner">GET /ignored-cookie</div>
            <main>
              <h1>Users Service Docs</h1>
              <p>Authenticate using Authorization: Bearer tokens or X-API-Key headers.</p>
              <p>Endpoint: GET /users/{userId}/posts/:postId</p>
              <pre>axios.post('https://api.example.com/v1/orders', { total: 10 })</pre>
              <pre>fetch('https://api.example.com/v1/items', { method: 'PUT' })</pre>
            </main>
          </body>
        </html>
        """
        parsed = parse_html_documentation(html, "https://api.example.com/docs")
        self.assertEqual(parsed.api_title, "Users Service Docs")
        pairs = {(ep.method, ep.path) for ep in parsed.endpoints}
        self.assertIn(("GET", "/users/{userId}/posts/:postId"), pairs)
        self.assertIn(("POST", "/v1/orders"), pairs)
        self.assertIn(("PUT", "/v1/items"), pairs)
        self.assertNotIn(("GET", "/ignored-nav-endpoint"), pairs)
        self.assertNotIn(("GET", "/ignored-cookie"), pairs)

        users_ep = next(ep for ep in parsed.endpoints if ep.path == "/users/{userId}/posts/:postId")
        self.assertEqual([p.name for p in users_ep.parameters], ["userId", "postId"])
        auth_types = {a.scheme_type for a in parsed.authentication}
        self.assertIn("http/bearer", auth_types)
        self.assertIn("apiKey", auth_types)

    def test_empty_malformed_unsupported_and_limited_html(self):
        empty_parsed = parse_html_documentation("", "https://docs.example.com/")
        self.assertEqual(empty_parsed.endpoints, [])
        self.assertEqual(empty_parsed.api_title, "docs.example.com")

        malformed = "<html><main><h1>Messy<p>GET /alpha<pre>axios.post('/beta'"
        malformed_parsed = parse_html_documentation(malformed, "https://docs.example.com/")
        self.assertTrue(any(ep.path == "/alpha" and ep.method == "GET" for ep in malformed_parsed.endpoints))

        no_endpoints = parse_html_documentation(
            "<html><body><main><h1>Marketing Page</h1><p>Welcome!</p></main></body></html>",
            "https://docs.example.com/",
        )
        self.assertEqual(no_endpoints.endpoints, [])
        self.assertTrue(any("No explicit endpoint patterns" in w for w in no_endpoints.extraction_warnings))

        limited = parse_html_documentation(
            "<main>GET /one\nPOST /two\n" + ("word " * 100) + "</main>",
            "https://docs.example.com/",
            max_text_chars=60,
            max_endpoints=1,
        )
        self.assertEqual(len(limited.endpoints), 1)
        self.assertTrue(any("truncated" in w for w in limited.extraction_warnings))
        self.assertTrue(any("reached the configured cap" in w for w in limited.extraction_warnings))


class TestDocumentationAgentAndAPI(unittest.TestCase):
    """D. Gemini Documentation Agent grounding, retries, errors, and FastAPI endpoint."""

    def test_successful_response_and_hallucinated_recommendation_filtering(self):
        parsed_doc = _sample_parsed_doc()
        settings = Settings(gemini_api_key=SecretStr("test-non-live-key"))

        payload = _GeminiDocumentationPayload(
            api_description_summary="Order management REST API.",
            recommended_endpoints=[
                RecommendedEndpoint(
                    path="/orders",
                    method="GET",
                    reason="Fetch order list",
                    required_parameters=[],
                    relevant_response_fields=["id", "total"],
                ),
                RecommendedEndpoint(
                    path="/orders",
                    method="GET",
                    reason="Duplicate recommendation should be deduplicated",
                ),
                RecommendedEndpoint(
                    path="/admin/hack",
                    method="DELETE",
                    reason="Invented endpoint not in documentation",
                ),
            ],
            integration_requirements_analysis="Call GET /orders to display recent orders.",
            integration_considerations=["Pass Bearer token in Authorization header."],
        )
        mock_resp = MagicMock()
        mock_resp.text = payload.model_dump_json()

        with patch("app.agents.documentation_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = mock_resp
            result = analyze_documentation_with_gemini(
                parsed_doc, "Display all recent orders in a dashboard table.", settings
            )

        self.assertEqual(result.analysis_status, "completed")
        self.assertEqual(result.api_description, "Order management REST API.")
        self.assertEqual(len(result.recommended_endpoints), 1)
        self.assertEqual(result.recommended_endpoints[0].path, "/orders")
        self.assertIn("GET /orders", result.integration_requirements_analysis)
        self.assertTrue(
            any("Filtered out 1 ungrounded endpoint recommendation" in w for w in result.extraction_warnings)
        )

    def test_invalid_model_responses_and_missing_fields(self):
        parsed_doc = _sample_parsed_doc()
        settings = Settings(gemini_api_key=SecretStr("test-non-live-key"))

        for bad_text in ("", "{malformed", json.dumps({"recommended_endpoints": []})):
            mock_resp = MagicMock()
            mock_resp.text = bad_text
            with patch("app.agents.documentation_agent.genai.Client") as mock_client:
                mock_client.return_value.models.generate_content.return_value = mock_resp
                with self.assertRaises(GeminiAnalysisError):
                    analyze_documentation_with_gemini(parsed_doc, "Fetch orders", settings)

    def test_rate_limit_retry_exhaustion_and_secret_safe_config(self):
        parsed_doc = _sample_parsed_doc()

        with self.assertRaises(GeminiConfigurationError):
            analyze_documentation_with_gemini(
                parsed_doc, "Fetch orders", Settings(gemini_api_key=None)
            )
        with self.assertRaises(GeminiConfigurationError):
            analyze_documentation_with_gemini(
                parsed_doc, "Fetch orders", Settings(gemini_api_key=SecretStr("PASTE_KEY_LOCALLY"))
            )

        secret_key = "test-doc-agent-secret-token"
        settings = Settings(gemini_api_key=SecretStr(secret_key))
        rate_err = APIError(429, {"error": {"message": "Rate limit exceeded"}}, None)
        ok_resp = MagicMock()
        ok_resp.text = _GeminiDocumentationPayload(
            integration_requirements_analysis="Recovered."
        ).model_dump_json()

        with (
            patch("app.agents.documentation_agent.time.sleep") as mock_sleep,
            patch("app.agents.documentation_agent.genai.Client") as mock_client,
        ):
            mock_client.return_value.models.generate_content.side_effect = [rate_err, ok_resp]
            res = analyze_documentation_with_gemini(parsed_doc, "Fetch orders", settings)
        self.assertEqual(res.integration_requirements_analysis, "Recovered.")
        self.assertEqual(mock_sleep.call_count, 1)

        with (
            patch("app.agents.documentation_agent.time.sleep") as mock_sleep,
            patch("app.agents.documentation_agent.genai.Client") as mock_client,
        ):
            mock_client.return_value.models.generate_content.side_effect = rate_err
            with self.assertRaises(GeminiAnalysisError):
                analyze_documentation_with_gemini(parsed_doc, "Fetch orders", settings)
        self.assertEqual(mock_sleep.call_count, 2)

        with patch("app.agents.documentation_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.side_effect = RuntimeError("TLS EOF")
            with self.assertRaises(GeminiAnalysisError) as ctx:
                analyze_documentation_with_gemini(parsed_doc, "Fetch orders", settings)
        self.assertNotIn(secret_key, str(ctx.exception))

    def test_end_to_end_run_documentation_analysis_and_api_routes(self):
        openapi_spec = {
            "openapi": "3.0.1",
            "info": {"title": "Mock Users API", "version": "1.0.0"},
            "paths": {
                "/users": {
                    "get": {
                        "summary": "List users",
                        "responses": {"200": {"description": "OK"}},
                    }
                }
            },
        }
        raw_http = _http_response_bytes(
            "200 OK", "application/json", json.dumps(openapi_spec).encode("utf-8")
        )
        ok_gemini = MagicMock()
        ok_gemini.text = _GeminiDocumentationPayload(
            recommended_endpoints=[
                RecommendedEndpoint(path="/users", method="GET", reason="Lists all users")
            ],
            integration_requirements_analysis="Use GET /users.",
        ).model_dump_json()

        settings = Settings(gemini_api_key=SecretStr("test-non-live-key"))
        with (
            patch(
                "app.services.documentation_fetcher.socket.getaddrinfo",
                return_value=_fake_addrinfo("93.184.216.34", 80),
            ),
            patch(
                "app.services.documentation_fetcher.socket.socket",
                side_effect=lambda af, st, pr=0: _MockHTTPStreamSocket(raw_http, af),
            ),
            patch("app.agents.documentation_agent.genai.Client") as mock_client,
        ):
            mock_client.return_value.models.generate_content.return_value = ok_gemini
            full_res = run_documentation_analysis(
                "http://api.example.com/openapi.json", "Display users list", settings
            )

        self.assertEqual(full_res.api_title, "Mock Users API")
        self.assertEqual(len(full_res.endpoints), 1)
        self.assertEqual(full_res.recommended_endpoints[0].path, "/users")

        # FastAPI route validation and error mapping
        client = TestClient(app)
        self.assertEqual(client.post("/api/documentation/analyze", json={}).status_code, 422)

        with patch(
            "app.main.run_documentation_analysis",
            side_effect=BlockedDocumentationDestinationError("Blocked local target"),
        ):
            self.assertEqual(
                client.post(
                    "/api/documentation/analyze",
                    json={"documentation_url": "http://127.0.0.1/spec.json", "integration_requirement": "List users"},
                ).status_code,
                403,
            )

        with patch(
            "app.main.run_documentation_analysis",
            side_effect=DocumentationNotFoundError("HTTP 404"),
        ):
            self.assertEqual(
                client.post(
                    "/api/documentation/analyze",
                    json={"documentation_url": "https://api.example.com/404", "integration_requirement": "List users"},
                ).status_code,
                404,
            )

        mock_api_out = DocumentationAnalysisResponse(
            documentation_url="https://api.example.com/openapi.json",
            api_title="Mock Users API",
            documentation_format="openapi_json",
            endpoints=[APIEndpoint(path="/users", method="GET")],
            integration_requirements_analysis="Use GET /users.",
        )
        with patch("app.main.run_documentation_analysis", return_value=mock_api_out):
            ok_http = client.post(
                "/api/documentation/analyze",
                json={"documentation_url": "https://api.example.com/openapi.json", "integration_requirement": "List users"},
            )
        self.assertEqual(ok_http.status_code, 200)
        self.assertEqual(ok_http.json()["api_title"], "Mock Users API")


if __name__ == "__main__":
    unittest.main(verbosity=2)
