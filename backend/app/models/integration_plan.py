"""Pydantic schemas for the Integration Planning Agent."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.api_documentation import DocumentationAnalysisResponse, HttpMethod
from app.models.repository import RepositoryAnalysisResponse

StepAction = Literal["create", "modify", "configure", "validate"]
EstimatedComplexity = Literal["low", "medium", "high"]


class IntegrationPlanRequest(BaseModel):
    """Request payload combining repository and documentation analyses."""

    model_config = ConfigDict(extra="forbid")

    repository_analysis: RepositoryAnalysisResponse
    documentation_analysis: DocumentationAnalysisResponse
    integration_requirement: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Natural-language requirement describing the desired integration",
    )

    @field_validator("integration_requirement")
    @classmethod
    def validate_non_empty_requirement(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank integration requirements."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Integration requirement is required.")
        return cleaned


class ImplementationStep(BaseModel):
    """A single ordered step in the integration implementation roadmap."""

    model_config = ConfigDict(extra="forbid")

    step_number: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    action: StepAction
    file_path: str | None = None
    purpose: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    dependencies: list[str] = Field(default_factory=list)
    implementation_details: list[str] = Field(default_factory=list)


class SelectedEndpoint(BaseModel):
    """An API endpoint selected for the integration from extracted documentation."""

    model_config = ConfigDict(extra="forbid")

    method: HttpMethod
    path: str = Field(..., min_length=1)
    purpose: str = Field(..., min_length=1)
    parameters: list[str] = Field(default_factory=list)
    response_fields: list[str] = Field(default_factory=list)


class IntegrationPlanResponse(BaseModel):
    """Structured, grounded implementation plan produced by the Planning Agent."""

    model_config = ConfigDict(extra="forbid")

    success: bool = True
    integration_summary: str = Field(..., min_length=1)
    selected_endpoints: list[SelectedEndpoint] = Field(default_factory=list)
    implementation_steps: list[ImplementationStep] = Field(default_factory=list)
    files_to_create: list[str] = Field(default_factory=list)
    files_to_modify: list[str] = Field(default_factory=list)
    dependencies_to_install: list[str] = Field(default_factory=list)
    validation_criteria: list[str] = Field(default_factory=list)
    security_considerations: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    estimated_complexity: EstimatedComplexity = "medium"
