"""Pydantic schemas for API documentation analysis requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
DocumentationFormat = Literal[
    "openapi_json",
    "openapi_yaml",
    "swagger_json",
    "swagger_yaml",
    "html",
]
ConfidenceLevel = Literal["high", "medium", "low"]
AnalysisStatus = Literal["completed", "failed"]


class DocumentationAnalyzeRequest(BaseModel):
    """Request payload to analyze external API documentation for an integration goal."""

    documentation_url: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Public HTTP/HTTPS URL to API documentation or an OpenAPI/Swagger spec",
    )
    integration_requirement: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Natural-language description of the desired API integration",
    )

    @field_validator("documentation_url")
    @classmethod
    def validate_non_empty_url(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank documentation URLs."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("API documentation URL is required.")
        return cleaned

    @field_validator("integration_requirement")
    @classmethod
    def validate_non_empty_requirement(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank integration requirements."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Integration requirement is required.")
        return cleaned


class APIParameter(BaseModel):
    """Normalized parameter specification for an API endpoint."""

    name: str
    location: Literal["path", "query", "header", "cookie", "unknown"] = "query"
    required: bool = False
    schema_type: str = "string"
    description: str = ""


class APIRequestBody(BaseModel):
    """Normalized request body metadata for an API endpoint."""

    required: bool = False
    content_types: list[str] = Field(default_factory=list)
    schema_summary: str = ""
    example: str | None = None


class APIResponseSpec(BaseModel):
    """Normalized response status specification for an API endpoint."""

    status_code: str
    description: str = ""
    schema_summary: str | None = None
    example: str | None = None


class APIAuthenticationScheme(BaseModel):
    """Authentication mechanism documented for the API."""

    name: str
    scheme_type: str
    location: str | None = None
    description: str = ""


class APIEndpoint(BaseModel):
    """Normalized API endpoint extracted from OpenAPI/Swagger or HTML docs."""

    path: str
    method: HttpMethod
    summary: str = ""
    description: str = ""
    parameters: list[APIParameter] = Field(default_factory=list)
    request_body: APIRequestBody | None = None
    responses: list[APIResponseSpec] = Field(default_factory=list)
    authentication_required: bool = False
    tags: list[str] = Field(default_factory=list)
    extraction_confidence: ConfidenceLevel = "high"


class RecommendedEndpoint(BaseModel):
    """Endpoint recommended by Gemini grounded in the extracted documentation."""

    path: str
    method: HttpMethod
    reason: str
    required_parameters: list[str] = Field(default_factory=list)
    relevant_response_fields: list[str] = Field(default_factory=list)


class DocumentationAnalysisResponse(BaseModel):
    """Structured API documentation analysis returned by FastAPI."""

    documentation_url: str
    api_title: str
    api_description: str = ""
    api_version: str = "unknown"
    documentation_format: DocumentationFormat
    base_urls: list[str] = Field(default_factory=list)
    authentication: list[APIAuthenticationScheme] = Field(default_factory=list)
    endpoints: list[APIEndpoint] = Field(default_factory=list)
    recommended_endpoints: list[RecommendedEndpoint] = Field(default_factory=list)
    integration_requirements_analysis: str
    integration_considerations: list[str] = Field(default_factory=list)
    extraction_warnings: list[str] = Field(default_factory=list)
    analysis_status: AnalysisStatus = "completed"
