"""LangGraph state definition for coordinated API integration workflows."""

from typing import TypedDict

from app.models.api_documentation import DocumentationAnalysisResponse
from app.models.code_generation import CodeGenerationResponse
from app.models.integration_plan import IntegrationPlanResponse
from app.models.repository import RepositoryAnalysisResponse
from app.models.workflow import WorkflowRunStatus

WORKFLOW_STAGES: tuple[str, ...] = (
    "repository_analysis",
    "documentation_analysis",
    "integration_planning",
    "code_generation",
)


class StageStateEntry(TypedDict):
    """Status and message tracked per workflow stage."""

    status: str
    message: str


class WorkflowState(TypedDict):
    """Shared state passed sequentially through the LangGraph orchestration nodes."""

    repository_url: str
    documentation_url: str
    integration_requirement: str
    repository_analysis: RepositoryAnalysisResponse | None
    documentation_analysis: DocumentationAnalysisResponse | None
    integration_plan: IntegrationPlanResponse | None
    code_generation: CodeGenerationResponse | None
    workflow_status: WorkflowRunStatus
    current_stage: str
    stage_status: dict[str, StageStateEntry]
    errors: list[str]
    warnings: list[str]


def create_initial_workflow_state(
    repository_url: str,
    documentation_url: str,
    integration_requirement: str,
) -> WorkflowState:
    """Create a clean, bounded initial WorkflowState for a workflow run."""
    return WorkflowState(
        repository_url=repository_url.strip(),
        documentation_url=documentation_url.strip(),
        integration_requirement=integration_requirement.strip(),
        repository_analysis=None,
        documentation_analysis=None,
        integration_plan=None,
        code_generation=None,
        workflow_status="pending",
        current_stage="repository_analysis",
        stage_status={
            stage: StageStateEntry(status="pending", message="Waiting to start.")
            for stage in WORKFLOW_STAGES
        },
        errors=[],
        warnings=[],
    )
