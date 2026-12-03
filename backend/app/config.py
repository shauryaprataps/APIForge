"""Application configuration managed via environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Resolve paths relative to the apiforge-ai project root
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_WORKSPACE_DIR = PROJECT_ROOT / "workspaces"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    app_name: str = Field(default="APIForge AI", alias="APP_NAME")
    app_description: str = Field(
        default=(
            "Autonomous API Integration Engineer powered by Generative AI. "
            "Analyses repositories, reads external API documentation, and "
            "generates validated integration code."
        ),
        alias="APP_DESCRIPTION",
    )
    app_version: str = Field(default="1.0.0", alias="APP_VERSION")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    debug: bool = Field(default=False, alias="DEBUG")

    host: str = Field(default="127.0.0.1", alias="HOST")
    port: int = Field(default=8000, alias="PORT")

    # Stored as SecretStr so secret values are masked in logs and never serialized
    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")

    # Repository cloning & scanning limits
    git_clone_timeout_seconds: int = Field(
        default=60, ge=5, le=300, alias="GIT_CLONE_TIMEOUT_SECONDS"
    )
    max_repo_size_mb: int = Field(default=150, ge=1, le=1000, alias="MAX_REPO_SIZE_MB")
    max_scanned_files: int = Field(
        default=500, ge=10, le=5000, alias="MAX_SCANNED_FILES"
    )
    max_file_size_bytes: int = Field(
        default=100 * 1024, ge=1024, le=1024 * 1024, alias="MAX_FILE_SIZE_BYTES"
    )
    max_ai_files: int = Field(default=50, ge=1, le=200, alias="MAX_AI_FILES")
    max_ai_context_chars: int = Field(
        default=60_000, ge=2000, le=200_000, alias="MAX_AI_CONTEXT_CHARS"
    )

    # API documentation fetching & parsing limits
    doc_fetch_timeout_seconds: int = Field(
        default=15, ge=3, le=60, alias="DOC_FETCH_TIMEOUT_SECONDS"
    )
    doc_max_response_bytes: int = Field(
        default=2 * 1024 * 1024, ge=10_240, le=10 * 1024 * 1024, alias="DOC_MAX_RESPONSE_BYTES"
    )
    doc_max_redirects: int = Field(default=5, ge=0, le=10, alias="DOC_MAX_REDIRECTS")
    doc_max_text_chars: int = Field(
        default=60_000, ge=2000, le=200_000, alias="DOC_MAX_TEXT_CHARS"
    )
    doc_max_endpoints: int = Field(default=100, ge=1, le=500, alias="DOC_MAX_ENDPOINTS")
    doc_max_examples_per_endpoint: int = Field(
        default=5, ge=1, le=20, alias="DOC_MAX_EXAMPLES_PER_ENDPOINT"
    )
    doc_max_schema_depth: int = Field(default=5, ge=1, le=10, alias="DOC_MAX_SCHEMA_DEPTH")

    # Code generation limits
    codegen_max_files: int = Field(default=10, ge=1, le=30, alias="CODEGEN_MAX_FILES")
    codegen_max_file_chars: int = Field(
        default=50_000, ge=1000, le=200_000, alias="CODEGEN_MAX_FILE_CHARS"
    )
    codegen_max_total_chars: int = Field(
        default=150_000, ge=5000, le=500_000, alias="CODEGEN_MAX_TOTAL_CHARS"
    )

    # Public deployment & rate-limit guards
    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    rate_limit_requests: int = Field(
        default=20, ge=1, le=1000, alias="RATE_LIMIT_REQUESTS"
    )
    rate_limit_window_seconds: int = Field(
        default=300, ge=10, le=3600, alias="RATE_LIMIT_WINDOW_SECONDS"
    )
    max_concurrent_ai_jobs: int = Field(
        default=4, ge=1, le=50, alias="MAX_CONCURRENT_AI_JOBS"
    )
    max_workspace_clones: int = Field(
        default=5, ge=1, le=50, alias="MAX_WORKSPACE_CLONES"
    )

    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        alias="ALLOWED_ORIGINS",
    )

    workspace_dir: Path = Field(default=DEFAULT_WORKSPACE_DIR, alias="WORKSPACE_DIR")

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: Any) -> list[str]:
        """Accept a JSON array or comma-separated origins, normalizing slashes and excluding '*'."""
        raw_items: list[str]
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                raw_items = [str(item) for item in parsed] if isinstance(parsed, list) else []
            else:
                raw_items = stripped.split(",")
        elif isinstance(value, list):
            raw_items = [str(item) for item in value]
        else:
            raw_items = ["http://localhost:5173", "http://127.0.0.1:5173"]

        normalized = [
            origin.strip().rstrip("/")
            for origin in raw_items
            if origin.strip() and origin.strip() != "*"
        ]
        return normalized or ["http://localhost:5173", "http://127.0.0.1:5173"]

    @field_validator("workspace_dir", mode="before")
    @classmethod
    def validate_workspace_dir(cls, value: Any) -> Path:
        """Keep workspace operations restricted inside the project workspaces directory."""
        base_workspace = DEFAULT_WORKSPACE_DIR.resolve()
        if value is None or str(value).strip() == "":
            return base_workspace

        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = (PROJECT_ROOT / candidate).resolve()
        else:
            candidate = candidate.resolve()

        if candidate != base_workspace and base_workspace not in candidate.parents:
            raise ValueError(
                "WORKSPACE_DIR must remain within the designated workspaces directory."
            )
        return candidate


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
