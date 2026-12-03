"""FastAPI entry point for the APIForge AI backend."""

from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agents.code_generation_agent import (
    CodegenGroundingError,
    InsufficientCodegenContextError,
    generate_code_with_gemini,
)
from app.agents.documentation_agent import run_documentation_analysis
from app.agents.planning_agent import (
    GeminiRateLimitError,
    InsufficientAnalysisDataError,
    PlanGroundingError,
    generate_integration_plan_with_gemini,
)
from app.agents.repository_agent import (
    GeminiAnalysisError,
    GeminiConfigurationError,
    run_repository_analysis,
)
from app.config import get_settings
from app.models import (
    CodeGenerationRequest,
    CodeGenerationResponse,
    DocumentationAnalysisResponse,
    DocumentationAnalyzeRequest,
    ErrorResponse,
    HealthResponse,
    IntegrationPlanRequest,
    IntegrationPlanResponse,
    RepositoryAnalysisResponse,
    RepositoryAnalyzeRequest,
    RootResponse,
    StatusResponse,
    WorkflowResponse,
    WorkflowRunRequest,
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
)
from app.services.github_service import (
    InvalidRepositoryURLError,
    RepositoryCloneError,
    RepositorySizeLimitError,
)
from app.utils.rate_limiter import (
    ConcurrencyLimitExceededError,
    RateLimitExceededError,
    enforce_public_ai_guard,
)
from app.workflow import run_integration_workflow

logger = logging.getLogger("apiforge.backend")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Ensure the designated workspace directory exists on startup."""
    settings.workspace_dir.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Accept", "Content-Type"],
)


async def _public_ai_guard(request: Request):
    """Apply per-IP rate limiting and global concurrency bounds on AI routes."""
    async for _ in enforce_public_ai_guard(request, settings):
        yield


@app.exception_handler(RateLimitExceededError)
async def rate_limit_handler(
    _: Request, exc: RateLimitExceededError
) -> JSONResponse:
    """Return HTTP 429 with Retry-After when public request quota is exceeded."""
    payload = ErrorResponse(error="RateLimitExceeded", detail=str(exc))
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        headers={"Retry-After": str(exc.retry_after_seconds)},
        content=payload.model_dump(),
    )


@app.exception_handler(ConcurrencyLimitExceededError)
async def concurrency_limit_handler(
    _: Request, exc: ConcurrencyLimitExceededError
) -> JSONResponse:
    """Return HTTP 503 with Retry-After when concurrent AI workers are saturated."""
    payload = ErrorResponse(error="ServiceBusy", detail=str(exc))
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        headers={"Retry-After": str(exc.retry_after_seconds)},
        content=payload.model_dump(),
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    """Return consistent JSON error payloads for HTTP exceptions."""
    payload = ErrorResponse(
        error="HTTPException",
        detail=str(exc.detail),
    )
    return JSONResponse(
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
        content=payload.model_dump(),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return clean error payloads for request validation failures."""
    payload = ErrorResponse(
        error="ValidationError",
        detail=str(exc.errors()),
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=payload.model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Catch unexpected errors without leaking internal traces or secrets."""
    logger.exception("Unhandled server exception: %s", type(exc).__name__)
    payload = ErrorResponse(
        error="InternalServerError",
        detail="An unexpected internal error occurred.",
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=payload.model_dump(),
    )


@app.get("/", response_model=RootResponse, tags=["General"])
async def read_root() -> RootResponse:
    """Return basic service greeting and operational status."""
    return RootResponse(
        message="Welcome to APIForge AI",
        status="running",
    )


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    """Return service health status for readiness and frontend connectivity checks."""
    return HealthResponse(
        status="healthy",
        application=settings.app_name,
    )


@app.get("/api/status", response_model=StatusResponse, tags=["Status"])
async def api_status() -> StatusResponse:
    """Return subsystem initialization status for the APIForge AI platform."""
    api_key_value = (
        settings.gemini_api_key.get_secret_value().strip()
        if settings.gemini_api_key
        else ""
    )
    ai_configured = bool(
        api_key_value
        and api_key_value not in {"your_gemini_api_key_here", "PASTE_KEY_LOCALLY"}
    )
    return StatusResponse(
        application=settings.app_name,
        backend="operational",
        ai_engine="configured" if ai_configured else "not_configured",
        workflow="ready",
    )


@app.post(
    "/api/repository/analyze",
    response_model=RepositoryAnalysisResponse,
    tags=["Repository Analysis"],
    dependencies=[Depends(_public_ai_guard)],
)
async def analyze_repository(
    payload: RepositoryAnalyzeRequest,
) -> RepositoryAnalysisResponse:
    """Clone a public GitHub repository and generate an architectural analysis."""
    try:
        return await run_in_threadpool(
            run_repository_analysis, payload.github_url, settings
        )
    except InvalidRepositoryURLError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except RepositorySizeLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)
        )
    except RepositoryCloneError as exc:
        detail = str(exc)
        lowered = detail.lower()
        if "not found" in lowered:
            code = status.HTTP_404_NOT_FOUND
        elif "authentication" in lowered:
            code = status.HTTP_403_FORBIDDEN
        elif "timed out" in lowered:
            code = status.HTTP_504_GATEWAY_TIMEOUT
        else:
            code = status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=detail)
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@app.post(
    "/api/documentation/analyze",
    response_model=DocumentationAnalysisResponse,
    tags=["Documentation Analysis"],
    dependencies=[Depends(_public_ai_guard)],
)
async def analyze_documentation(
    payload: DocumentationAnalyzeRequest,
) -> DocumentationAnalysisResponse:
    """Fetch, parse, and analyze public API documentation for an integration requirement."""
    try:
        return await run_in_threadpool(
            run_documentation_analysis,
            payload.documentation_url,
            payload.integration_requirement,
            settings,
        )
    except InvalidDocumentationURLError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except (BlockedDocumentationDestinationError, DocumentationAccessDeniedError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except DocumentationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentationTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)
        )
    except (InvalidOpenAPISpecError, UnsupportedDocumentationFormatError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        )
    except DocumentationFetchTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)
        )
    except (DocumentationFetchError, GeminiAnalysisError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )


@app.post(
    "/api/integration/plan",
    response_model=IntegrationPlanResponse,
    tags=["Integration Planning"],
    dependencies=[Depends(_public_ai_guard)],
)
async def create_integration_plan(
    payload: IntegrationPlanRequest,
) -> IntegrationPlanResponse:
    """Generate a grounded implementation plan from repository and documentation analyses."""
    try:
        return await run_in_threadpool(
            generate_integration_plan_with_gemini,
            payload,
            settings,
        )
    except InsufficientAnalysisDataError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except PlanGroundingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        )
    except GeminiRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)
        )
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@app.post(
    "/api/code-generation/generate",
    response_model=CodeGenerationResponse,
    tags=["Code Generation"],
    dependencies=[Depends(_public_ai_guard)],
)
async def generate_code(
    payload: CodeGenerationRequest,
) -> CodeGenerationResponse:
    """Generate grounded source files and unified diffs from an approved plan."""
    try:
        return await run_in_threadpool(
            generate_code_with_gemini,
            payload,
            settings,
        )
    except InsufficientCodegenContextError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except CodegenGroundingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        )
    except GeminiRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)
        )
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@app.post(
    "/api/workflow/run",
    response_model=WorkflowResponse,
    tags=["Workflow Orchestration"],
    dependencies=[Depends(_public_ai_guard)],
)
async def run_workflow(payload: WorkflowRunRequest) -> WorkflowResponse:
    """Execute the coordinated LangGraph workflow across all three agents."""
    return await run_in_threadpool(run_integration_workflow, payload, settings)
