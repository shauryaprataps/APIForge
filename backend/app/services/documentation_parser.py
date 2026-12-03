"""HTML API documentation parser using BeautifulSoup4."""

import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

from app.models.api_documentation import (
    APIAuthenticationScheme,
    APIEndpoint,
    APIParameter,
    APIResponseSpec,
    HttpMethod,
)
from app.services.openapi_parser import ParsedDocumentation

_NOISE_TAGS: tuple[str, ...] = (
    "script",
    "style",
    "noscript",
    "svg",
    "iframe",
    "nav",
    "footer",
    "aside",
)
_NOISE_ATTR_RE = re.compile(
    r"(cookie|consent|banner|sidebar|navbar|nav-menu|breadcrumb|advertisement|adsense|social-share)",
    re.IGNORECASE,
)

# Explicit REST notation: e.g., "GET /users" or "POST /api/v1/orders/{id}"
_EXPLICIT_ENDPOINT_RE = re.compile(
    r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/[A-Za-z0-9_./{}:-]+)"
)
# Code snippet URLs (e.g. fetch('https://api.example.com/users'))
_URL_RE = re.compile(r"https?://[A-Za-z0-9.-]+(?::\d+)?(?:/[A-Za-z0-9_./{}:?=&%-]*)?")
_FETCH_METHOD_RE = re.compile(r"method\s*:\s*['\"](GET|POST|PUT|PATCH|DELETE)['\"]", re.IGNORECASE)
_AXIOS_METHOD_RE = re.compile(
    r"\baxios\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_PATH_PARAM_RE = re.compile(r"\{([A-Za-z0-9_]+)\}|:([A-Za-z0-9_]+)")


def _strip_noise_elements(soup: BeautifulSoup) -> None:
    """Remove navigation, scripts, styles, cookie banners, and non-content elements."""
    for tag_name in _NOISE_TAGS:
        for el in soup.find_all(tag_name):
            el.decompose()

    for el in list(soup.find_all(True)):
        if not isinstance(el, Tag) or el.attrs is None:
            continue
        el_id = str(el.get("id", ""))
        el_classes = " ".join(el.get("class", [])) if isinstance(el.get("class"), list) else str(el.get("class", ""))
        role = str(el.get("role", ""))
        if role.lower() in ("navigation", "banner", "contentinfo"):
            el.decompose()
            continue
        if _NOISE_ATTR_RE.search(el_id) or _NOISE_ATTR_RE.search(el_classes):
            el.decompose()


def _select_main_container(soup: BeautifulSoup) -> Tag:
    """Select the primary documentation container, falling back to body or root."""
    for selector in ("main", "article", "[role='main']", ".markdown-body", ".docs-content"):
        found = soup.select_one(selector)
        if found is not None:
            return found
    return soup.body or soup


def _extract_auth_hints(text: str) -> list[APIAuthenticationScheme]:
    """Detect conservative authentication indicators mentioned in HTML documentation."""
    lowered = text.lower()
    schemes: list[APIAuthenticationScheme] = []

    if "bearer " in lowered or "authorization: bearer" in lowered:
        schemes.append(
            APIAuthenticationScheme(
                name="Bearer Authentication",
                scheme_type="http/bearer",
                location="header",
                description="Documentation mentions Bearer token authorization (detected heuristically from HTML).",
            )
        )
    if "x-api-key" in lowered or "api_key" in lowered or "api key" in lowered:
        schemes.append(
            APIAuthenticationScheme(
                name="API Key",
                scheme_type="apiKey",
                location="header",
                description="Documentation mentions an API key (detected heuristically from HTML).",
            )
        )
    if "oauth 2" in lowered or "oauth2" in lowered:
        schemes.append(
            APIAuthenticationScheme(
                name="OAuth 2.0",
                scheme_type="oauth2",
                location=None,
                description="Documentation references OAuth 2.0 (detected heuristically from HTML).",
            )
        )
    return schemes


def _infer_path_params(path: str) -> list[APIParameter]:
    """Extract path parameter placeholders such as {id} or :id."""
    params: list[APIParameter] = []
    seen: set[str] = set()
    for match in _PATH_PARAM_RE.finditer(path):
        param_name = match.group(1) or match.group(2)
        if param_name and param_name not in seen:
            seen.add(param_name)
            params.append(
                APIParameter(
                    name=param_name,
                    location="path",
                    required=True,
                    schema_type="string",
                    description="Path parameter extracted from endpoint template.",
                )
            )
    return params


def _normalize_path(raw_path: str) -> str | None:
    """Clean trailing punctuation from extracted URL paths."""
    cleaned = raw_path.strip().rstrip(".,;:'\")`")
    if not cleaned.startswith("/"):
        return None
    if len(cleaned) > 1 and cleaned.endswith("/"):
        cleaned = cleaned.rstrip("/")
    # Ignore obvious static asset references
    if cleaned.lower().endswith((".png", ".jpg", ".css", ".js", ".svg", ".ico", ".woff2")):
        return None
    return cleaned


def parse_html_documentation(
    html_text: str,
    documentation_url: str,
    max_text_chars: int = 60_000,
    max_endpoints: int = 100,
    max_examples_per_endpoint: int = 5,
) -> ParsedDocumentation:
    """Parse HTML API documentation into clean text and conservative endpoint candidates."""
    soup = BeautifulSoup(html_text, "html.parser")

    page_title = ""
    if soup.title and soup.title.string:
        page_title = soup.title.string.strip()

    _strip_noise_elements(soup)
    main_container = _select_main_container(soup)

    h1 = main_container.find("h1")
    h1_text = h1.get_text(" ", strip=True) if h1 else ""
    api_title = h1_text or page_title or urlparse(documentation_url).netloc

    headings = [
        h.get_text(" ", strip=True)
        for h in main_container.find_all(["h1", "h2", "h3", "h4"])
        if h.get_text(strip=True)
    ]

    code_blocks = [
        pre.get_text("\n", strip=True)
        for pre in main_container.find_all("pre")
        if pre.get_text(strip=True)
    ]

    # Build clean readable documentation text preserving structure
    lines = [
        line.strip()
        for line in main_container.get_text("\n").splitlines()
        if line.strip()
    ]
    cleaned_text = "\n".join(lines)
    text_truncated = len(cleaned_text) > max_text_chars
    bounded_text = cleaned_text[:max_text_chars]

    # Extract base URLs referenced in docs/code blocks (excluding obvious non-API doc sites if possible)
    doc_host = urlparse(documentation_url).netloc.lower()
    base_url_candidates: list[str] = []
    for url_match in _URL_RE.findall(bounded_text):
        parsed = urlparse(url_match)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in base_url_candidates and (
            parsed.netloc.lower() == doc_host
            or "api." in parsed.netloc.lower()
            or "jsonplaceholder" in parsed.netloc.lower()
        ):
            base_url_candidates.append(origin)

    # Extract conservative endpoint candidates
    endpoints_map: dict[tuple[str, str], APIEndpoint] = {}
    warnings: list[str] = [
        "Parsed from HTML documentation rather than a formal OpenAPI/Swagger spec; endpoint details and confidence indicators are heuristic."
    ]
    if text_truncated:
        warnings.append(
            f"HTML documentation text exceeded {max_text_chars} characters and was truncated."
        )

    def _add_candidate(
        method: HttpMethod,
        path: str,
        summary: str,
        confidence: str,
        example_snippet: str | None = None,
    ) -> None:
        if len(endpoints_map) >= max_endpoints:
            return
        key = (method, path)
        if key in endpoints_map:
            existing = endpoints_map[key]
            if (
                example_snippet
                and len(existing.responses) < max_examples_per_endpoint
                and not any(r.example == example_snippet for r in existing.responses)
            ):
                existing.responses.append(
                    APIResponseSpec(
                        status_code="example",
                        description="Example snippet extracted from HTML documentation",
                        example=example_snippet[:500],
                    )
                )
            return

        responses = []
        if example_snippet:
            responses.append(
                APIResponseSpec(
                    status_code="example",
                    description="Example snippet extracted from HTML documentation",
                    example=example_snippet[:500],
                )
            )

        endpoints_map[key] = APIEndpoint(
            path=path,
            method=method,
            summary=summary,
            description="",
            parameters=_infer_path_params(path),
            request_body=None,
            responses=responses,
            authentication_required=False,
            tags=[],
            extraction_confidence=confidence,  # type: ignore[arg-type]
        )

    # 1. Explicit "METHOD /path" references in documentation text
    for method, raw_path in _EXPLICIT_ENDPOINT_RE.findall(bounded_text):
        norm_path = _normalize_path(raw_path)
        if norm_path:
            _add_candidate(
                method=method.upper(),  # type: ignore[arg-type]
                path=norm_path,
                summary="Explicit method and path reference found in HTML documentation.",
                confidence="medium",
            )

    # 2. HTTP client code examples inside <pre> blocks (fetch / axios)
    for block in code_blocks:
        for ax_method, ax_target in _AXIOS_METHOD_RE.findall(block):
            parsed_target = urlparse(ax_target)
            norm_path = _normalize_path(parsed_target.path or ax_target)
            if norm_path:
                _add_candidate(
                    method=ax_method.upper(),  # type: ignore[arg-type]
                    path=norm_path,
                    summary="Extracted from axios code example in HTML documentation.",
                    confidence="medium",
                    example_snippet=block,
                )

        if "fetch(" in block:
            method_match = _FETCH_METHOD_RE.search(block)
            inferred_method: HttpMethod = (
                method_match.group(1).upper() if method_match else "GET"  # type: ignore[assignment]
            )
            confidence = "medium" if method_match else "low"
            for url_str in _URL_RE.findall(block):
                parsed_u = urlparse(url_str)
                norm_path = _normalize_path(parsed_u.path)
                if norm_path:
                    _add_candidate(
                        method=inferred_method,
                        path=norm_path,
                        summary="Extracted from fetch() code example in HTML documentation.",
                        confidence=confidence,
                        example_snippet=block,
                    )

    if len(endpoints_map) >= max_endpoints:
        warnings.append(
            f"HTML endpoint extraction reached the configured cap ({max_endpoints})."
        )
    if not endpoints_map:
        warnings.append(
            "No explicit endpoint patterns were detected deterministically in HTML; review the documentation text."
        )

    auth_schemes = _extract_auth_hints(bounded_text)
    meta_desc = ""
    desc_tag = soup.find("meta", attrs={"name": "description"})
    if isinstance(desc_tag, Tag) and isinstance(desc_tag.get("content"), str):
        meta_desc = desc_tag["content"].strip()

    header_context = (
        f"Title: {api_title}\n"
        f"Headings: {' | '.join(headings[:25])}\n\n"
        f"{bounded_text}"
    )[:max_text_chars]

    return ParsedDocumentation(
        documentation_url=documentation_url,
        api_title=api_title,
        api_description=meta_desc,
        api_version="unknown",
        documentation_format="html",
        base_urls=base_url_candidates[:10],
        authentication=auth_schemes,
        endpoints=list(endpoints_map.values()),
        extracted_text=header_context,
        extraction_warnings=warnings,
    )
