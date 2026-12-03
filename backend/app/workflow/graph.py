"""LangGraph StateGraph assembly, conditional routing, and execution runner."""

from langgraph.graph import END, START, StateGraph

from app.config import Settings, get_settings
from app.models.workflow import (
    WorkflowResponse,
    WorkflowRunRequest,
    WorkflowStageStatus,
)
from app.workflow.nodes import (
    code_generation_node,
    documentation_analysis_node,
    integration_planning_node,
    repository_analysis_node,
)
from app.workflow.state import (
    WORKFLOW_STAGES,
    WorkflowState,
    create_initial_workflow_state,
)


def route_after_repository(state: WorkflowState) -> str:
    """Proceed to documentation analysis only if repository analysis succeeded."""
    repo_stage = state.get("stage_status", {}).get("repository_analysis", {})
    repo_result = state.get("repository_analysis")
    if (
        repo_stage.get("status") == "completed"
        and repo_result is not None
        and repo_result.analysis_status == "completed"
    ):
        return "documentation_analysis"
    return END


def route_after_documentation(state: WorkflowState) -> str:
    """Proceed to integration planning only if documentation analysis succeeded."""
    doc_stage = state.get("stage_status", {}).get("documentation_analysis", {})
    doc_result = state.get("documentation_analysis")
    if (
        doc_stage.get("status") == "completed"
        and doc_result is not None
        and doc_result.analysis_status == "completed"
    ):
        return "integration_planning"
    return END


def route_after_planning(state: WorkflowState) -> str:
    """Proceed to code generation only if integration planning succeeded."""
    plan_stage = state.get("stage_status", {}).get("integration_planning", {})
    plan_result = state.get("integration_plan")
    if (
        plan_stage.get("status") == "completed"
        and plan_result is not None
        and plan_result.success
    ):
        return "code_generation"
    return END


def build_workflow_graph(settings: Settings | None = None):
    """Compile the sequential LangGraph StateGraph with conditional failure routing."""
    active_settings = settings or get_settings()

    graph = StateGraph(WorkflowState)
    graph.add_node(
        "repository_analysis",
        lambda state: repository_analysis_node(state, active_settings),
    )
    graph.add_node(
        "documentation_analysis",
        lambda state: documentation_analysis_node(state, active_settings),
    )
    graph.add_node(
        "integration_planning",
        lambda state: integration_planning_node(state, active_settings),
    )
    graph.add_node(
        "code_generation",
        lambda state: code_generation_node(state, active_settings),
    )

    graph.add_edge(START, "repository_analysis")
    graph.add_conditional_edges(
        "repository_analysis",
        route_after_repository,
        {
            "documentation_analysis": "documentation_analysis",
            END: END,
        },
    )
    graph.add_conditional_edges(
        "documentation_analysis",
        route_after_documentation,
        {
            "integration_planning": "integration_planning",
            END: END,
        },
    )
    graph.add_conditional_edges(
        "integration_planning",
        route_after_planning,
        {
            "code_generation": "code_generation",
            END: END,
        },
    )
    graph.add_edge("code_generation", END)

    return graph.compile()


def _build_execution_summary(
    final_state: WorkflowState,
    ordered_stages: list[WorkflowStageStatus],
) -> str:
    """Build a concise human-readable summary of the workflow outcome."""
    if final_state.get("workflow_status") == "completed":
        codegen = final_state.get("code_generation")
        file_count = len(codegen.generated_files) if codegen else 0
        return (
            "Completed all 4 workflow stages (Repository Analysis, Documentation Analysis, "
            f"Integration Planning, and Code Generation with {file_count} file(s))."
        )

    failed_stage = next((s for s in ordered_stages if s.status == "failed"), None)
    completed_count = sum(1 for s in ordered_stages if s.status == "completed")
    if failed_stage:
        return (
            f"Workflow stopped at '{failed_stage.stage_name}' after "
            f"{completed_count} completed stage(s)."
        )
    return "Workflow did not complete."


def run_integration_workflow(
    request: WorkflowRunRequest,
    settings: Settings | None = None,
) -> WorkflowResponse:
    """Initialize state, run the compiled LangGraph workflow, and return WorkflowResponse."""
    active_settings = settings or get_settings()
    compiled_graph = build_workflow_graph(active_settings)

    initial_state = create_initial_workflow_state(
        repository_url=request.repository_url,
        documentation_url=request.documentation_url,
        integration_requirement=request.integration_requirement,
    )
    final_state: WorkflowState = compiled_graph.invoke(initial_state)

    raw_stage_status = final_state.get("stage_status", {})
    ordered_stages = [
        WorkflowStageStatus(
            stage_name=stage,  # type: ignore[arg-type]
            status=raw_stage_status.get(stage, {}).get("status", "pending"),  # type: ignore[arg-type]
            message=raw_stage_status.get(stage, {}).get("message", ""),
        )
        for stage in WORKFLOW_STAGES
    ]

    succeeded = final_state.get("workflow_status") == "completed"
    return WorkflowResponse(
        success=succeeded,
        workflow_status="completed" if succeeded else "failed",
        repository_analysis=final_state.get("repository_analysis"),
        documentation_analysis=final_state.get("documentation_analysis"),
        integration_plan=final_state.get("integration_plan"),
        code_generation=final_state.get("code_generation"),
        stage_status=ordered_stages,
        errors=final_state.get("errors", []),
        warnings=final_state.get("warnings", []),
        execution_summary=_build_execution_summary(final_state, ordered_stages),
    )
