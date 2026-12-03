"""Pydantic schemas for repository analysis requests and structured responses."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class RepositoryAnalyzeRequest(BaseModel):
    """Request payload to analyze a public GitHub repository."""

    github_url: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Public GitHub repository URL (e.g., https://github.com/owner/repo)",
    )

    @field_validator("github_url")
    @classmethod
    def strip_url(cls, value: str) -> str:
        """Trim surrounding whitespace and reject empty URLs."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("GitHub repository URL is required.")
        return cleaned


class ImportantFile(BaseModel):
    """An existing important file identified in the repository."""

    path: str = Field(..., description="Relative file path within the repository")
    purpose: str = Field(..., description="Role or responsibility of this file")


class RecommendedIntegrationFile(BaseModel):
    """A recommended file location for implementing future API integrations."""

    path: str = Field(..., description="Relative file path to modify or create")
    action: Literal["modify", "create"] = Field(
        ...,
        description="Whether this existing file should be modified or a new file created",
    )
    reason: str = Field(..., description="Why this file is suitable for API integration")


class RepositoryAnalysisResponse(BaseModel):
    """Structured architectural report for an analyzed GitHub repository."""

    repository_name: str
    repository_url: str
    frameworks: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    package_manager: str = "unknown"
    dependencies: list[str] = Field(default_factory=list)
    important_files: list[ImportantFile] = Field(default_factory=list)
    architecture_summary: str
    existing_api_patterns: list[str] = Field(default_factory=list)
    recommended_integration_files: list[RecommendedIntegrationFile] = Field(
        default_factory=list
    )
    integration_considerations: list[str] = Field(default_factory=list)
    analysis_status: Literal["completed", "failed"] = "completed"
