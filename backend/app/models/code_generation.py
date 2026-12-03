"""Pydantic schemas for the Code Generation Agent."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.api_documentation import DocumentationAnalysisResponse
from app.models.integration_plan import IntegrationPlanResponse
from app.models.repository import RepositoryAnalysisResponse

CodeGenerationAction = Literal["create", "modify"]

MAX_GENERATED_FILES = 10
MAX_GENERATED_FILE_CHARS = 50_000
MAX_TOTAL_GENERATED_CHARS = 150_000


def _validate_relative_posix_path(raw_path: str) -> str:
    """Validate and normalize a relative POSIX repository path."""
    cleaned = raw_path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]

    if not cleaned:
        raise ValueError("Generated file path must not be empty.")
    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        raise ValueError(f"Absolute or drive-letter paths are forbidden: {raw_path}")
    if cleaned.endswith("/"):
        raise ValueError(f"Generated file path must refer to a file, not a directory: {raw_path}")

    parts = cleaned.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Path traversal or empty segments are forbidden: {raw_path}")

    return cleaned


class CodeGenerationRequest(BaseModel):
    """Request payload combining analyses and approved plan for code generation."""

    model_config = ConfigDict(extra="forbid")

    repository_analysis: RepositoryAnalysisResponse
    documentation_analysis: DocumentationAnalysisResponse
    integration_plan: IntegrationPlanResponse
    integration_requirement: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Original natural-language integration requirement",
    )

    @field_validator("integration_requirement")
    @classmethod
    def validate_non_empty_requirement(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank requirements."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Integration requirement is required.")
        return cleaned


class GeneratedFile(BaseModel):
    """A single complete generated or modified source file for review."""

    model_config = ConfigDict(extra="forbid")

    file_path: str = Field(..., min_length=1, max_length=300)
    action: CodeGenerationAction
    language: str = Field(..., min_length=1, max_length=60)
    purpose: str = Field(..., min_length=1, max_length=500)
    content: str = Field(..., min_length=1, max_length=MAX_GENERATED_FILE_CHARS)
    unified_diff: str | None = Field(default=None, max_length=100_000)
    explanation: str = Field(..., min_length=1, max_length=2000)

    @field_validator("file_path")
    @classmethod
    def validate_file_path(cls, value: str) -> str:
        """Enforce safe relative POSIX paths."""
        return _validate_relative_posix_path(value)

    @field_validator("content")
    @classmethod
    def validate_non_blank_content(cls, value: str) -> str:
        """Reject empty or whitespace-only source code."""
        if not value.strip():
            raise ValueError("Generated file content must not be empty.")
        return value

    @field_validator("language", "purpose", "explanation")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        """Trim and ensure required descriptive metadata is non-blank."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class CodeGenerationResponse(BaseModel):
    """Structured output produced by the Code Generation Agent."""

    model_config = ConfigDict(extra="forbid")

    success: bool = True
    generation_summary: str = Field(..., min_length=1, max_length=2000)
    generated_files: list[GeneratedFile] = Field(
        default_factory=list,
        max_length=MAX_GENERATED_FILES,
    )
    dependencies_to_install: list[str] = Field(default_factory=list)
    implementation_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_generated_collection(self) -> "CodeGenerationResponse":
        """Reject duplicate file paths and enforce total generated output size."""
        seen: set[str] = set()
        total_chars = 0
        for item in self.generated_files:
            if item.file_path in seen:
                raise ValueError(f"Duplicate generated file path: {item.file_path}")
            seen.add(item.file_path)
            total_chars += len(item.content)

        if total_chars > MAX_TOTAL_GENERATED_CHARS:
            raise ValueError(
                f"Total generated content ({total_chars} chars) exceeds limit of {MAX_TOTAL_GENERATED_CHARS} chars."
            )
        return self
