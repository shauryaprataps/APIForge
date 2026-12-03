"""OpenAPI 3.0, OpenAPI 3.1, and Swagger 2.0 specification parser."""

from dataclasses import dataclass, field
import json
from typing import Any

from app.models.api_documentation import (
    APIAuthenticationScheme,
    APIEndpoint,
    APIParameter,
    APIRequestBody,
    APIResponseSpec,
    DocumentationFormat,
)
from app.services.documentation_fetcher import InvalidOpenAPISpecError

_VALID_HTTP_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options"}
)


@dataclass
class ParsedDocumentation:
    """Normalized intermediate representation passed to the Gemini Documentation Agent."""

    documentation_url: str
    api_title: str
    api_description: str
    api_version: str
    documentation_format: DocumentationFormat
    base_urls: list[str] = field(default_factory=list)
    authentication: list[APIAuthenticationScheme] = field(default_factory=list)
    endpoints: list[APIEndpoint] = field(default_factory=list)
    extracted_text: str = ""
    extraction_warnings: list[str] = field(default_factory=list)


def _resolve_local_ref(
    spec: dict[str, Any],
    ref: str,
    warnings: list[str],
) -> dict[str, Any] | None:
    """Resolve a local JSON pointer ($ref starting with '#/') without fetching external URLs."""
    if not ref.startswith("#/"):
        warning = "External $ref references were ignored and not fetched for security reasons."
        if warning not in warnings:
            warnings.append(warning)
        return None

    parts = [p.replace("~1", "/").replace("~0", "~") for p in ref[2:].split("/")]
    current: Any = spec
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None

    return current if isinstance(current, dict) else None


def _summarize_schema(
    schema: Any,
    spec: dict[str, Any],
    warnings: list[str],
    depth: int = 0,
    max_depth: int = 5,
    visited_refs: frozenset[str] = frozenset(),
) -> str:
    """Produce a concise, bounded textual representation of an OpenAPI/JSON schema."""
    if not isinstance(schema, dict):
        return "unknown"

    if "$ref" in schema and isinstance(schema["$ref"], str):
        ref = schema["$ref"]
        if ref in visited_refs:
            return f"recursive({ref.split('/')[-1]})"
        if depth >= max_depth:
            return f"ref({ref.split('/')[-1]})"
        resolved = _resolve_local_ref(spec, ref, warnings)
        if resolved is None:
            return f"ref({ref.split('/')[-1]})"
        return _summarize_schema(
            resolved,
            spec,
            warnings,
            depth=depth + 1,
            max_depth=max_depth,
            visited_refs=visited_refs | {ref},
        )

    if depth >= max_depth:
        return str(schema.get("type", "object"))

    for composite in ("oneOf", "anyOf", "allOf"):
        if isinstance(schema.get(composite), list) and schema[composite]:
            sub_parts = [
                _summarize_schema(
                    sub, spec, warnings, depth + 1, max_depth, visited_refs
                )
                for sub in schema[composite][:4]
            ]
            return f"{composite}({', '.join(sub_parts)})"

    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        schema_type = "|".join(str(t) for t in schema_type)

    if schema_type == "array" or "items" in schema:
        items_summary = _summarize_schema(
            schema.get("items", {}),
            spec,
            warnings,
            depth=depth + 1,
            max_depth=max_depth,
            visited_refs=visited_refs,
        )
        return f"array<{items_summary}>"

    properties = schema.get("properties")
    if isinstance(properties, dict) and properties:
        required_fields = set(schema.get("required", [])) if isinstance(schema.get("required"), list) else set()
        prop_parts: list[str] = []
        for prop_name, prop_schema in list(properties.items())[:15]:
            prop_type = _summarize_schema(
                prop_schema,
                spec,
                warnings,
                depth=depth + 1,
                max_depth=max_depth,
                visited_refs=visited_refs,
            )
            marker = "*" if prop_name in required_fields else ""
            prop_parts.append(f"{prop_name}{marker}: {prop_type}")
        if len(properties) > 15:
            prop_parts.append(f"... +{len(properties) - 15} more")
        return "{ " + ", ".join(prop_parts) + " }"

    fmt = schema.get("format")
    base_type = str(schema_type or "object")
    return f"{base_type}({fmt})" if fmt else base_type


def _format_example(value: Any, limit: int = 500) -> str | None:
    """Serialize an OpenAPI example value into a bounded string."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, indent=2)
        except (TypeError, ValueError):
            text = str(value)
    return text[:limit] + ("..." if len(text) > limit else "")


def _extract_base_urls(spec: dict[str, Any]) -> list[str]:
    """Extract server base URLs for OpenAPI 3.x or Swagger 2.0."""
    urls: list[str] = []

    servers = spec.get("servers")
    if isinstance(servers, list):
        for server in servers:
            if not isinstance(server, dict):
                continue
            raw_url = server.get("url")
            if not isinstance(raw_url, str) or not raw_url.strip():
                continue
            resolved_url = raw_url.strip()
            variables = server.get("variables")
            if isinstance(variables, dict):
                for var_name, var_cfg in variables.items():
                    if isinstance(var_cfg, dict) and "default" in var_cfg:
                        resolved_url = resolved_url.replace(
                            f"{{{var_name}}}", str(var_cfg["default"])
                        )
            urls.append(resolved_url)

    # Swagger 2.0 host + basePath + schemes
    host = spec.get("host")
    if isinstance(host, str) and host.strip():
        schemes = spec.get("schemes")
        scheme = (
            schemes[0]
            if isinstance(schemes, list) and schemes and isinstance(schemes[0], str)
            else "https"
        )
        base_path = spec.get("basePath", "")
        if not isinstance(base_path, str):
            base_path = ""
        urls.append(f"{scheme}://{host.strip()}{base_path}")

    return list(dict.fromkeys(urls))


def _extract_auth_schemes(spec: dict[str, Any]) -> tuple[list[APIAuthenticationScheme], bool]:
    """Extract security schemes and whether global security is enabled."""
    schemes_raw: dict[str, Any] = {}
    components = spec.get("components")
    if isinstance(components, dict) and isinstance(components.get("securitySchemes"), dict):
        schemes_raw = components["securitySchemes"]
    elif isinstance(spec.get("securityDefinitions"), dict):
        schemes_raw = spec["securityDefinitions"]

    schemes: list[APIAuthenticationScheme] = []
    for name, cfg in schemes_raw.items():
        if not isinstance(cfg, dict):
            continue
        scheme_type = str(cfg.get("type", "unknown"))
        if scheme_type == "http" and isinstance(cfg.get("scheme"), str):
            scheme_type = f"http/{cfg['scheme']}"
        location = cfg.get("in") if isinstance(cfg.get("in"), str) else None
        description = str(cfg.get("description", "")).strip()
        if isinstance(cfg.get("name"), str) and location:
            header_note = f"Parameter name: {cfg['name']}"
            description = f"{description} ({header_note})".strip() if description else header_note
        schemes.append(
            APIAuthenticationScheme(
                name=str(name),
                scheme_type=scheme_type,
                location=location,
                description=description,
            )
        )

    global_security = spec.get("security")
    global_required = isinstance(global_security, list) and len(global_security) > 0
    return schemes, global_required


def _extract_parameters(
    raw_params: list[Any],
    spec: dict[str, Any],
    warnings: list[str],
    max_schema_depth: int,
) -> tuple[list[APIParameter], APIRequestBody | None]:
    """Normalize OpenAPI/Swagger parameters and Swagger 2.0 body/formData params."""
    normalized: list[APIParameter] = []
    swagger_body: APIRequestBody | None = None
    seen: set[tuple[str, str]] = set()

    for param in raw_params:
        if not isinstance(param, dict):
            continue
        if "$ref" in param and isinstance(param["$ref"], str):
            resolved = _resolve_local_ref(spec, param["$ref"], warnings)
            if resolved is None:
                continue
            param = resolved

        name = str(param.get("name", "")).strip()
        if not name:
            continue

        loc = str(param.get("in", "query")).lower()
        if loc == "body":
            swagger_body = APIRequestBody(
                required=bool(param.get("required", False)),
                content_types=["application/json"],
                schema_summary=_summarize_schema(
                    param.get("schema", {}), spec, warnings, max_depth=max_schema_depth
                ),
            )
            continue

        if loc not in ("path", "query", "header", "cookie"):
            loc = "unknown"

        schema_obj = param.get("schema") if isinstance(param.get("schema"), dict) else param
        schema_type = _summarize_schema(
            schema_obj, spec, warnings, max_depth=max_schema_depth
        )

        key = (loc, name)
        if key in seen:
            continue
        seen.add(key)

        normalized.append(
            APIParameter(
                name=name,
                location=loc,  # type: ignore[arg-type]
                required=bool(param.get("required", False)) or loc == "path",
                schema_type=schema_type,
                description=str(param.get("description", "")).strip(),
            )
        )

    return normalized, swagger_body


def _extract_request_body(
    operation: dict[str, Any],
    spec: dict[str, Any],
    warnings: list[str],
    max_schema_depth: int,
) -> APIRequestBody | None:
    """Extract OpenAPI 3.x requestBody metadata."""
    rb = operation.get("requestBody")
    if not isinstance(rb, dict):
        return None
    if "$ref" in rb and isinstance(rb["$ref"], str):
        rb = _resolve_local_ref(spec, rb["$ref"], warnings) or {}

    content = rb.get("content")
    if not isinstance(content, dict) or not content:
        return APIRequestBody(required=bool(rb.get("required", False)))

    content_types = [str(ct) for ct in content.keys()]
    first_media = next(iter(content.values()))
    schema_summary = ""
    example = None
    if isinstance(first_media, dict):
        if "schema" in first_media:
            schema_summary = _summarize_schema(
                first_media["schema"], spec, warnings, max_depth=max_schema_depth
            )
        example = _format_example(first_media.get("example"))
        if not example and isinstance(first_media.get("examples"), dict):
            first_ex = next(iter(first_media["examples"].values()), None)
            if isinstance(first_ex, dict):
                example = _format_example(first_ex.get("value"))

    return APIRequestBody(
        required=bool(rb.get("required", False)),
        content_types=content_types,
        schema_summary=schema_summary,
        example=example,
    )


def _extract_responses(
    operation: dict[str, Any],
    spec: dict[str, Any],
    warnings: list[str],
    max_schema_depth: int,
    max_examples: int,
) -> list[APIResponseSpec]:
    """Extract normalized response status codes, schemas, and bounded examples."""
    raw_responses = operation.get("responses")
    if not isinstance(raw_responses, dict):
        return []

    specs: list[APIResponseSpec] = []
    examples_used = 0
    for status_code, resp_obj in raw_responses.items():
        if not isinstance(resp_obj, dict):
            continue
        if "$ref" in resp_obj and isinstance(resp_obj["$ref"], str):
            resp_obj = _resolve_local_ref(spec, resp_obj["$ref"], warnings) or {}

        description = str(resp_obj.get("description", "")).strip()
        schema_summary: str | None = None
        example: str | None = None

        # OpenAPI 3.x response content
        content = resp_obj.get("content")
        if isinstance(content, dict) and content:
            first_media = content.get("application/json") or next(iter(content.values()))
            if isinstance(first_media, dict):
                if "schema" in first_media:
                    schema_summary = _summarize_schema(
                        first_media["schema"], spec, warnings, max_depth=max_schema_depth
                    )
                if examples_used < max_examples:
                    example = _format_example(first_media.get("example"))
                    if not example and isinstance(first_media.get("examples"), dict):
                        first_ex = next(iter(first_media["examples"].values()), None)
                        if isinstance(first_ex, dict):
                            example = _format_example(first_ex.get("value"))
                    if example:
                        examples_used += 1
        # Swagger 2.0 response schema
        elif "schema" in resp_obj:
            schema_summary = _summarize_schema(
                resp_obj["schema"], spec, warnings, max_depth=max_schema_depth
            )

        specs.append(
            APIResponseSpec(
                status_code=str(status_code),
                description=description,
                schema_summary=schema_summary,
                example=example,
            )
        )

    return specs


def parse_openapi_specification(
    spec: dict[str, Any],
    documentation_url: str,
    documentation_format: DocumentationFormat,
    max_endpoints: int = 100,
    max_examples_per_endpoint: int = 5,
    max_schema_depth: int = 5,
    max_text_chars: int = 60_000,
) -> ParsedDocumentation:
    """Parse an OpenAPI 3.0/3.1 or Swagger 2.0 dictionary into normalized models."""
    openapi_ver = spec.get("openapi")
    swagger_ver = spec.get("swagger")

    if openapi_ver is not None:
        if not isinstance(openapi_ver, str) or not openapi_ver.startswith("3."):
            raise InvalidOpenAPISpecError(
                f"Unsupported OpenAPI version '{openapi_ver}'. Expected OpenAPI 3.0 or 3.1."
            )
    elif swagger_ver is not None:
        if str(swagger_ver) != "2.0":
            raise InvalidOpenAPISpecError(
                f"Unsupported Swagger version '{swagger_ver}'. Expected Swagger 2.0."
            )
    else:
        raise InvalidOpenAPISpecError(
            "Specification missing 'openapi' or 'swagger' version declaration."
        )

    paths = spec.get("paths")
    if not isinstance(paths, dict):
        raise InvalidOpenAPISpecError(
            "OpenAPI/Swagger specification must include a 'paths' object."
        )

    info = spec.get("info") if isinstance(spec.get("info"), dict) else {}
    api_title = str(info.get("title") or "Untitled API").strip()
    api_description = str(info.get("description") or "").strip()
    api_version = str(info.get("version") or "unknown").strip()

    warnings: list[str] = []
    base_urls = _extract_base_urls(spec)
    auth_schemes, global_auth_required = _extract_auth_schemes(spec)

    endpoints: list[APIEndpoint] = []
    truncated = False

    for raw_path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        if "$ref" in path_item and isinstance(path_item["$ref"], str):
            path_item = _resolve_local_ref(spec, path_item["$ref"], warnings) or {}

        path_level_params = (
            path_item.get("parameters")
            if isinstance(path_item.get("parameters"), list)
            else []
        )

        for method_key, operation in path_item.items():
            method_lower = str(method_key).lower()
            if method_lower not in _VALID_HTTP_METHODS:
                continue
            if not isinstance(operation, dict):
                continue

            if len(endpoints) >= max_endpoints:
                truncated = True
                break

            op_params = (
                operation.get("parameters")
                if isinstance(operation.get("parameters"), list)
                else []
            )
            # Operation parameters override path-level parameters of same (in, name)
            merged_raw = [*op_params, *path_level_params]
            parameters, swagger_body = _extract_parameters(
                merged_raw, spec, warnings, max_schema_depth
            )

            request_body = _extract_request_body(
                operation, spec, warnings, max_schema_depth
            )
            if request_body is None and swagger_body is not None:
                request_body = swagger_body

            responses = _extract_responses(
                operation,
                spec,
                warnings,
                max_schema_depth,
                max_examples_per_endpoint,
            )

            op_security = operation.get("security")
            if isinstance(op_security, list):
                auth_required = len(op_security) > 0
            else:
                auth_required = global_auth_required

            tags = (
                [str(t) for t in operation["tags"] if isinstance(t, str)]
                if isinstance(operation.get("tags"), list)
                else []
            )

            endpoints.append(
                APIEndpoint(
                    path=str(raw_path),
                    method=method_lower.upper(),  # type: ignore[arg-type]
                    summary=str(operation.get("summary") or "").strip(),
                    description=str(operation.get("description") or "").strip(),
                    parameters=parameters,
                    request_body=request_body,
                    responses=responses,
                    authentication_required=auth_required,
                    tags=tags,
                    extraction_confidence="high",
                )
            )

        if truncated:
            break

    if truncated:
        warnings.append(
            f"Specification exceeded the endpoint cap ({max_endpoints}); remaining endpoints were omitted."
        )

    # Compact serialized summary for Gemini context
    summary_payload = {
        "title": api_title,
        "version": api_version,
        "description": api_description[:1500],
        "base_urls": base_urls,
        "authentication": [a.model_dump() for a in auth_schemes],
        "endpoints": [ep.model_dump() for ep in endpoints],
    }
    extracted_text = json.dumps(summary_payload, indent=2)[:max_text_chars]

    return ParsedDocumentation(
        documentation_url=documentation_url,
        api_title=api_title,
        api_description=api_description,
        api_version=api_version,
        documentation_format=documentation_format,
        base_urls=base_urls,
        authentication=auth_schemes,
        endpoints=endpoints,
        extracted_text=extracted_text,
        extraction_warnings=warnings,
    )
