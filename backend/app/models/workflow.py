"""Pydantic schemas for LangGraph workflow execution requests and responses."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.api_documentation import DocumentationAnalysisResponse
from app.models.code_generation import CodeGenerationResponse
from app.models.integration_plan import IntegrationPlanResponse
from app.models.repository import RepositoryAnalysisResponse

WorkflowRunStatus = Literal["pending", "running", "completed", "failed"]
StageRunStatus = Literal["pending", "running", "completed", "failed", "skipped"]
WorkflowStageName = Literal[
    "repository_analysis",
    "documentation_analysis",
    "integration_planning",
    "code_generation",
]


class WorkflowRunRequest(BaseModel):
    """Request payload to execute the complete LangGraph integration workflow."""

    model_config = ConfigDict(extra="forbid")

    repository_url: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Public GitHub repository URL",
    )
    documentation_url: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Public HTTP/HTTPS API documentation or OpenAPI specification URL",
    )
    integration_requirement: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Natural-language description of the integration requirement",
    )

    @field_validator("repository_url", "documentation_url", "integration_requirement")
    @classmethod
    def validate_non_empty(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank input values."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty.")
        return cleaned


class WorkflowStageStatus(BaseModel):
    """Execution status of a single stage in the LangGraph workflow."""

    model_config = ConfigDict(extra="forbid")

    stage_name: WorkflowStageName
    status: StageRunStatus
    message: str = ""


class WorkflowResponse(BaseModel):
    """Structured output returned by the coordinated LangGraph workflow."""

    model_config = ConfigDict(extra="forbid")

    success: bool
    workflow_status: WorkflowRunStatus
    repository_analysis: RepositoryAnalysisResponse | None = None
    documentation_analysis: DocumentationAnalysisResponse | None = None
    integration_plan: IntegrationPlanResponse | None = None
    code_generation: CodeGenerationResponse | None = None
    stage_status: list[WorkflowStageStatus] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution_summary: str
