"""LangGraph workflow nodes orchestrating the existing APIForge AI agents."""

import logging
from typing import Any

from pydantic import ValidationError

from app.agents.code_generation_agent import (
    CodegenGroundingError,
    InsufficientCodegenContextError,
    generate_code_with_gemini,
)
from app.agents.documentation_agent import run_documentation_analysis
from app.agents.planning_agent import (
    InsufficientAnalysisDataError,
    PlanGroundingError,
    generate_integration_plan_with_gemini,
)
from app.agents.repository_agent import (
    GeminiAnalysisError,
    GeminiConfigurationError,
    run_repository_analysis,
)
from app.config import Settings, get_settings
from app.models.code_generation import CodeGenerationRequest
from app.models.integration_plan import IntegrationPlanRequest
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
from app.workflow.state import StageStateEntry, WorkflowState

logger = logging.getLogger("apiforge.workflow.nodes")

_SAFE_DOMAIN_EXCEPTIONS = (
    InvalidRepositoryURLError,
    RepositoryCloneError,
    RepositorySizeLimitError,
    InvalidDocumentationURLError,
    BlockedDocumentationDestinationError,
    DocumentationAccessDeniedError,
    DocumentationNotFoundError,
    DocumentationTooLargeError,
    UnsupportedDocumentationFormatError,
    InvalidOpenAPISpecError,
    DocumentationFetchTimeoutError,
    DocumentationFetchError,
    InsufficientAnalysisDataError,
    PlanGroundingError,
    InsufficientCodegenContextError,
    CodegenGroundingError,
    GeminiConfigurationError,
    GeminiAnalysisError,
    ValidationError,
)


def _safe_error_message(exc: Exception, stage_label: str) -> str:
    """Return a user-safe error message without leaking secrets or stack traces."""
    if isinstance(exc, _SAFE_DOMAIN_EXCEPTIONS):
        return str(exc)
    logger.warning("Unexpected error in %s node: %s", stage_label, type(exc).__name__)
    return f"An unexpected error occurred during {stage_label}."


def _merge_warnings(existing: list[str], incoming: list[str]) -> list[str]:
    """Deduplicate warnings while preserving original order."""
    return list(dict.fromkeys([*existing, *(w for w in incoming if w.strip())]))


def repository_analysis_node(
    state: WorkflowState,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Node 1: Execute the Repository Analysis Agent and store structured output."""
    active_settings = settings or get_settings()
    stage_status = dict(state.get("stage_status", {}))
    errors = list(state.get("errors", []))
    warnings = list(state.get("warnings", []))

    try:
        repo_result = run_repository_analysis(state["repository_url"], active_settings)
    except Exception as exc:
        safe_msg = _safe_error_message(exc, "repository analysis")
        stage_status["repository_analysis"] = StageStateEntry(
            status="failed",
            message=safe_msg,
        )
        stage_status["documentation_analysis"] = StageStateEntry(
            status="skipped",
            message="Skipped because repository analysis failed.",
        )
        stage_status["integration_planning"] = StageStateEntry(
            status="skipped",
            message="Skipped because repository analysis failed.",
        )
        stage_status["code_generation"] = StageStateEntry(
            status="skipped",
            message="Skipped because repository analysis failed.",
        )
        errors.append(f"Repository Analysis: {safe_msg}")
        return {
            "repository_analysis": None,
            "workflow_status": "failed",
            "current_stage": "repository_analysis",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    stage_status["repository_analysis"] = StageStateEntry(
        status="completed",
        message=f"Analyzed repository '{repo_result.repository_name}'.",
    )
    return {
        "repository_analysis": repo_result,
        "workflow_status": "running",
        "current_stage": "documentation_analysis",
        "stage_status": stage_status,
        "errors": errors,
        "warnings": warnings,
    }


def documentation_analysis_node(
    state: WorkflowState,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Node 2: Execute the API Documentation Analysis Agent and store structured output."""
    active_settings = settings or get_settings()
    stage_status = dict(state.get("stage_status", {}))
    errors = list(state.get("errors", []))
    warnings = list(state.get("warnings", []))

    repo_analysis = state.get("repository_analysis")
    if repo_analysis is None or repo_analysis.analysis_status != "completed":
        stage_status["documentation_analysis"] = StageStateEntry(
            status="skipped",
            message="Skipped because repository analysis did not complete.",
        )
        stage_status["integration_planning"] = StageStateEntry(
            status="skipped",
            message="Skipped because upstream analyses did not complete.",
        )
        stage_status["code_generation"] = StageStateEntry(
            status="skipped",
            message="Skipped because upstream analyses did not complete.",
        )
        return {
            "documentation_analysis": None,
            "workflow_status": "failed",
            "current_stage": "documentation_analysis",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    try:
        doc_result = run_documentation_analysis(
            state["documentation_url"],
            state["integration_requirement"],
            active_settings,
        )
    except Exception as exc:
        safe_msg = _safe_error_message(exc, "documentation analysis")
        stage_status["documentation_analysis"] = StageStateEntry(
            status="failed",
            message=safe_msg,
        )
        stage_status["integration_planning"] = StageStateEntry(
            status="skipped",
            message="Skipped because documentation analysis failed.",
        )
        stage_status["code_generation"] = StageStateEntry(
            status="skipped",
            message="Skipped because documentation analysis failed.",
        )
        errors.append(f"Documentation Analysis: {safe_msg}")
        return {
            "documentation_analysis": None,
            "workflow_status": "failed",
            "current_stage": "documentation_analysis",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    stage_status["documentation_analysis"] = StageStateEntry(
        status="completed",
        message=(
            f"Parsed {len(doc_result.endpoints)} endpoint(s) from "
            f"'{doc_result.api_title}' ({doc_result.documentation_format})."
        ),
    )
    warnings = _merge_warnings(warnings, doc_result.extraction_warnings)
    return {
        "documentation_analysis": doc_result,
        "workflow_status": "running",
        "current_stage": "integration_planning",
        "stage_status": stage_status,
        "errors": errors,
        "warnings": warnings,
    }


def integration_planning_node(
    state: WorkflowState,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Node 3: Consume both upstream analyses and run the Integration Planning Agent."""
    active_settings = settings or get_settings()
    stage_status = dict(state.get("stage_status", {}))
    errors = list(state.get("errors", []))
    warnings = list(state.get("warnings", []))

    repo_analysis = state.get("repository_analysis")
    doc_analysis = state.get("documentation_analysis")
    if (
        repo_analysis is None
        or repo_analysis.analysis_status != "completed"
        or doc_analysis is None
        or doc_analysis.analysis_status != "completed"
    ):
        stage_status["integration_planning"] = StageStateEntry(
            status="skipped",
            message="Skipped because required upstream analysis outputs are missing.",
        )
        stage_status["code_generation"] = StageStateEntry(
            status="skipped",
            message="Skipped because required upstream analysis outputs are missing.",
        )
        return {
            "integration_plan": None,
            "workflow_status": "failed",
            "current_stage": "integration_planning",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    try:
        plan_request = IntegrationPlanRequest(
            repository_analysis=repo_analysis,
            documentation_analysis=doc_analysis,
            integration_requirement=state["integration_requirement"],
        )
        plan_result = generate_integration_plan_with_gemini(
            plan_request, active_settings
        )
    except Exception as exc:
        safe_msg = _safe_error_message(exc, "integration planning")
        stage_status["integration_planning"] = StageStateEntry(
            status="failed",
            message=safe_msg,
        )
        stage_status["code_generation"] = StageStateEntry(
            status="skipped",
            message="Skipped because integration planning failed.",
        )
        errors.append(f"Integration Planning: {safe_msg}")
        return {
            "integration_plan": None,
            "workflow_status": "failed",
            "current_stage": "integration_planning",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    stage_status["integration_planning"] = StageStateEntry(
        status="completed",
        message=(
            f"Generated {len(plan_result.implementation_steps)}-step plan "
            f"(complexity: {plan_result.estimated_complexity})."
        ),
    )
    warnings = _merge_warnings(warnings, plan_result.warnings)
    return {
        "integration_plan": plan_result,
        "workflow_status": "running",
        "current_stage": "code_generation",
        "stage_status": stage_status,
        "errors": errors,
        "warnings": warnings,
    }


def code_generation_node(
    state: WorkflowState,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Node 4: Consume all upstream outputs and run the Code Generation Agent."""
    active_settings = settings or get_settings()
    stage_status = dict(state.get("stage_status", {}))
    errors = list(state.get("errors", []))
    warnings = list(state.get("warnings", []))

    repo_analysis = state.get("repository_analysis")
    doc_analysis = state.get("documentation_analysis")
    plan = state.get("integration_plan")

    if (
        repo_analysis is None
        or repo_analysis.analysis_status != "completed"
        or doc_analysis is None
        or doc_analysis.analysis_status != "completed"
        or plan is None
        or not plan.success
    ):
        stage_status["code_generation"] = StageStateEntry(
            status="skipped",
            message="Skipped because upstream planning or analysis outputs are incomplete.",
        )
        return {
            "code_generation": None,
            "workflow_status": "failed",
            "current_stage": "code_generation",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    try:
        codegen_request = CodeGenerationRequest(
            repository_analysis=repo_analysis,
            documentation_analysis=doc_analysis,
            integration_plan=plan,
            integration_requirement=state["integration_requirement"],
        )
        codegen_result = generate_code_with_gemini(codegen_request, active_settings)
    except Exception as exc:
        safe_msg = _safe_error_message(exc, "code generation")
        stage_status["code_generation"] = StageStateEntry(
            status="failed",
            message=safe_msg,
        )
        errors.append(f"Code Generation: {safe_msg}")
        return {
            "code_generation": None,
            "workflow_status": "failed",
            "current_stage": "code_generation",
            "stage_status": stage_status,
            "errors": errors,
            "warnings": warnings,
        }

    stage_status["code_generation"] = StageStateEntry(
        status="completed",
        message=f"Generated {len(codegen_result.generated_files)} file(s) for manual review.",
    )
    warnings = _merge_warnings(warnings, codegen_result.warnings)
    return {
        "code_generation": codegen_result,
        "workflow_status": "completed",
        "current_stage": "completed",
        "stage_status": stage_status,
        "errors": errors,
        "warnings": warnings,
    }
