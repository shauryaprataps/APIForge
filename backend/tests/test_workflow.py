"""Automated test suite for Milestone 5: LangGraph Workflow Orchestration."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from app.agents.code_generation_agent import CodegenGroundingError
from app.agents.planning_agent import PlanGroundingError
from app.agents.repository_agent import GeminiAnalysisError
from app.config import Settings
from app.main import app
from app.models.api_documentation import (
    APIEndpoint,
    APIResponseSpec,
    DocumentationAnalysisResponse,
)
from app.models.code_generation import (
    CodeGenerationRequest,
    CodeGenerationResponse,
    GeneratedFile,
)
from app.models.integration_plan import (
    ImplementationStep,
    IntegrationPlanRequest,
    IntegrationPlanResponse,
    SelectedEndpoint,
)
from app.models.repository import (
    ImportantFile,
    RecommendedIntegrationFile,
    RepositoryAnalysisResponse,
)
from app.models.workflow import WorkflowRunRequest
from app.services.documentation_fetcher import (
    DocumentationFetchError,
    InvalidDocumentationURLError,
)
from app.services.github_service import (
    InvalidRepositoryURLError,
    RepositoryCloneError,
)
from app.workflow.graph import run_integration_workflow


def _mock_repo_result() -> RepositoryAnalysisResponse:
    return RepositoryAnalysisResponse(
        repository_name="create-react-app",
        repository_url="https://github.com/facebook/create-react-app",
        frameworks=["React"],
        languages=["JavaScript"],
        package_manager="npm",
        dependencies=["react"],
        important_files=[ImportantFile(path="src/App.js", purpose="Root component")],
        architecture_summary="React application template.",
        existing_api_patterns=[],
        recommended_integration_files=[
            RecommendedIntegrationFile(
                path="src/App.js",
                action="modify",
                reason="Add API call",
            )
        ],
        integration_considerations=[],
        analysis_status="completed",
    )


def _mock_doc_result() -> DocumentationAnalysisResponse:
    return DocumentationAnalysisResponse(
        documentation_url="https://petstore.swagger.io/v2/swagger.json",
        api_title="Swagger Petstore",
        api_description="Petstore API",
        api_version="1.0.7",
        documentation_format="swagger_json",
        base_urls=["https://petstore.swagger.io/v2"],
        authentication=[],
        endpoints=[
            APIEndpoint(
                path="/pet/findByStatus",
                method="GET",
                summary="Finds Pets by status",
                responses=[APIResponseSpec(status_code="200", description="OK")],
                extraction_confidence="high",
            )
        ],
        recommended_endpoints=[],
        integration_requirements_analysis="GET /pet/findByStatus lists pets.",
        integration_considerations=[],
        extraction_warnings=["Sample doc warning"],
        analysis_status="completed",
    )


def _mock_plan_result() -> IntegrationPlanResponse:
    return IntegrationPlanResponse(
        success=True,
        integration_summary="Integrate GET /pet/findByStatus into App.js.",
        selected_endpoints=[
            SelectedEndpoint(
                method="GET",
                path="/pet/findByStatus",
                purpose="Fetch pets",
            )
        ],
        implementation_steps=[
            ImplementationStep(
                step_number=1,
                title="Update App component",
                description="Fetch pets and display results.",
                action="modify",
                file_path="src/App.js",
                purpose="Display API data",
                rationale="Main entry component",
            )
        ],
        files_to_create=[],
        files_to_modify=["src/App.js"],
        dependencies_to_install=[],
        validation_criteria=["Verify pets render cleanly"],
        security_considerations=["Validate response payload"],
        assumptions=[],
        warnings=["Sample plan warning"],
        estimated_complexity="low",
    )


def _mock_codegen_result() -> CodeGenerationResponse:
    return CodeGenerationResponse(
        success=True,
        generation_summary="Generated App.js modification.",
        generated_files=[
            GeneratedFile(
                file_path="src/App.js",
                action="modify",
                language="javascript",
                purpose="Integrate Petstore API",
                content="export default function App() { return null; }\n",
                unified_diff="--- a/src/App.js\n+++ b/src/App.js\n@@ -1 +1 @@\n-old\n+new",
                explanation="Fetches pets by status.",
            )
        ],
        dependencies_to_install=[],
        implementation_notes=[],
        warnings=["Sample codegen warning"],
        assumptions=[],
    )


def _sample_workflow_request() -> WorkflowRunRequest:
    return WorkflowRunRequest(
        repository_url="https://github.com/facebook/create-react-app",
        documentation_url="https://petstore.swagger.io/v2/swagger.json",
        integration_requirement="Integrate Petstore pets endpoint into React.",
    )


class TestWorkflowGraphAndAgents(unittest.TestCase):
    """Graph execution, conditional routing, and mocked agent integration tests."""

    def test_all_four_stages_succeed(self):
        repo_res = _mock_repo_result()
        doc_res = _mock_doc_result()
        plan_res = _mock_plan_result()
        codegen_res = _mock_codegen_result()
        req = _sample_workflow_request()
        settings = Settings(gemini_api_key="test-key")

        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=repo_res) as mock_repo,
            patch("app.workflow.nodes.run_documentation_analysis", return_value=doc_res) as mock_doc,
            patch("app.workflow.nodes.generate_integration_plan_with_gemini", return_value=plan_res) as mock_plan,
            patch("app.workflow.nodes.generate_code_with_gemini", return_value=codegen_res) as mock_codegen,
        ):
            result = run_integration_workflow(req, settings)

        mock_repo.assert_called_once_with(req.repository_url, settings)
        mock_doc.assert_called_once_with(
            req.documentation_url, req.integration_requirement, settings
        )
        mock_plan.assert_called_once()
        mock_codegen.assert_called_once()
        passed_codegen_req, passed_cg_settings = mock_codegen.call_args.args
        self.assertIsInstance(passed_codegen_req, CodeGenerationRequest)
        self.assertEqual(passed_codegen_req.repository_analysis, repo_res)
        self.assertEqual(passed_codegen_req.documentation_analysis, doc_res)
        self.assertEqual(passed_codegen_req.integration_plan, plan_res)
        self.assertEqual(passed_cg_settings, settings)

        self.assertTrue(result.success)
        self.assertEqual(result.workflow_status, "completed")
        self.assertEqual(result.repository_analysis, repo_res)
        self.assertEqual(result.documentation_analysis, doc_res)
        self.assertEqual(result.integration_plan, plan_res)
        self.assertEqual(result.code_generation, codegen_res)
        self.assertEqual(
            [s.status for s in result.stage_status],
            ["completed", "completed", "completed", "completed"],
        )
        self.assertEqual(result.errors, [])
        self.assertIn("Sample doc warning", result.warnings)
        self.assertIn("Sample plan warning", result.warnings)
        self.assertIn("Sample codegen warning", result.warnings)

    def test_repository_failure_skips_downstream_nodes(self):
        req = _sample_workflow_request()
        settings = Settings(gemini_api_key="test-key")

        with (
            patch(
                "app.workflow.nodes.run_repository_analysis",
                side_effect=RepositoryCloneError("Repository not found."),
            ) as mock_repo,
            patch("app.workflow.nodes.run_documentation_analysis") as mock_doc,
            patch("app.workflow.nodes.generate_integration_plan_with_gemini") as mock_plan,
            patch("app.workflow.nodes.generate_code_with_gemini") as mock_codegen,
        ):
            result = run_integration_workflow(req, settings)

        mock_repo.assert_called_once()
        mock_doc.assert_not_called()
        mock_plan.assert_not_called()
        mock_codegen.assert_not_called()

        self.assertFalse(result.success)
        self.assertEqual(result.workflow_status, "failed")
        self.assertIsNone(result.repository_analysis)
        self.assertIsNone(result.documentation_analysis)
        self.assertIsNone(result.integration_plan)
        self.assertIsNone(result.code_generation)
        self.assertEqual(
            [s.status for s in result.stage_status],
            ["failed", "skipped", "skipped", "skipped"],
        )
        self.assertTrue(any("Repository not found." in e for e in result.errors))

    def test_documentation_failure_preserves_repo_and_skips_planning_and_codegen(self):
        repo_res = _mock_repo_result()
        req = _sample_workflow_request()
        settings = Settings(gemini_api_key="test-key")

        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=repo_res) as mock_repo,
            patch(
                "app.workflow.nodes.run_documentation_analysis",
                side_effect=DocumentationFetchError("Upstream 502 error."),
            ) as mock_doc,
            patch("app.workflow.nodes.generate_integration_plan_with_gemini") as mock_plan,
            patch("app.workflow.nodes.generate_code_with_gemini") as mock_codegen,
        ):
            result = run_integration_workflow(req, settings)

        mock_repo.assert_called_once()
        mock_doc.assert_called_once()
        mock_plan.assert_not_called()
        mock_codegen.assert_not_called()

        self.assertFalse(result.success)
        self.assertEqual(result.workflow_status, "failed")
        self.assertEqual(result.repository_analysis, repo_res)
        self.assertIsNone(result.documentation_analysis)
        self.assertIsNone(result.integration_plan)
        self.assertIsNone(result.code_generation)
        self.assertEqual(
            [s.status for s in result.stage_status],
            ["completed", "failed", "skipped", "skipped"],
        )

    def test_planning_failure_preserves_repo_and_doc_and_skips_codegen(self):
        repo_res = _mock_repo_result()
        doc_res = _mock_doc_result()
        req = _sample_workflow_request()
        settings = Settings(gemini_api_key="test-key")

        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=repo_res),
            patch("app.workflow.nodes.run_documentation_analysis", return_value=doc_res),
            patch(
                "app.workflow.nodes.generate_integration_plan_with_gemini",
                side_effect=PlanGroundingError("All endpoints were ungrounded."),
            ),
            patch("app.workflow.nodes.generate_code_with_gemini") as mock_codegen,
        ):
            result = run_integration_workflow(req, settings)

        mock_codegen.assert_not_called()
        self.assertFalse(result.success)
        self.assertEqual(result.workflow_status, "failed")
        self.assertEqual(result.repository_analysis, repo_res)
        self.assertEqual(result.documentation_analysis, doc_res)
        self.assertIsNone(result.integration_plan)
        self.assertIsNone(result.code_generation)
        self.assertEqual(
            [s.status for s in result.stage_status],
            ["completed", "completed", "failed", "skipped"],
        )
        self.assertTrue(any("All endpoints were ungrounded." in e for e in result.errors))

    def test_codegen_failure_preserves_all_three_upstream_outputs(self):
        repo_res = _mock_repo_result()
        doc_res = _mock_doc_result()
        plan_res = _mock_plan_result()
        req = _sample_workflow_request()
        settings = Settings(gemini_api_key="test-key")

        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=repo_res),
            patch("app.workflow.nodes.run_documentation_analysis", return_value=doc_res),
            patch("app.workflow.nodes.generate_integration_plan_with_gemini", return_value=plan_res),
            patch(
                "app.workflow.nodes.generate_code_with_gemini",
                side_effect=CodegenGroundingError("Unplanned file path."),
            ) as mock_codegen,
        ):
            result = run_integration_workflow(req, settings)

        mock_codegen.assert_called_once()
        self.assertFalse(result.success)
        self.assertEqual(result.workflow_status, "failed")
        self.assertEqual(result.repository_analysis, repo_res)
        self.assertEqual(result.documentation_analysis, doc_res)
        self.assertEqual(result.integration_plan, plan_res)
        self.assertIsNone(result.code_generation)
        self.assertEqual(
            [s.status for s in result.stage_status],
            ["completed", "completed", "completed", "failed"],
        )
        self.assertTrue(any("Unplanned file path." in e for e in result.errors))

    def test_unexpected_exception_sanitized(self):
        req = _sample_workflow_request()
        settings = Settings(gemini_api_key="test-key")

        with patch(
            "app.workflow.nodes.run_repository_analysis",
            side_effect=RuntimeError("INTERNAL_SECRET_DO_NOT_LEAK"),
        ):
            result = run_integration_workflow(req, settings)

        self.assertFalse(result.success)
        self.assertFalse(any("INTERNAL_SECRET_DO_NOT_LEAK" in e for e in result.errors))
        self.assertTrue(any("unexpected error" in e.lower() for e in result.errors))


class TestWorkflowAPIEndpoint(unittest.TestCase):
    """FastAPI POST /api/workflow/run and regression endpoint tests."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_existing_health_and_status_endpoints(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/health").status_code, 200)
        st = self.client.get("/api/status")
        self.assertEqual(st.status_code, 200)
        self.assertEqual(st.json()["workflow"], "ready")

    def test_valid_complete_workflow_endpoint(self):
        payload = _sample_workflow_request().model_dump()
        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=_mock_repo_result()),
            patch("app.workflow.nodes.run_documentation_analysis", return_value=_mock_doc_result()),
            patch(
                "app.workflow.nodes.generate_integration_plan_with_gemini",
                return_value=_mock_plan_result(),
            ),
            patch(
                "app.workflow.nodes.generate_code_with_gemini",
                return_value=_mock_codegen_result(),
            ),
        ):
            resp = self.client.post("/api/workflow/run", json=payload)

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["workflow_status"], "completed")
        self.assertIsNotNone(data["repository_analysis"])
        self.assertIsNotNone(data["documentation_analysis"])
        self.assertIsNotNone(data["integration_plan"])
        self.assertIsNotNone(data["code_generation"])
        self.assertEqual(
            [s["status"] for s in data["stage_status"]],
            ["completed", "completed", "completed", "completed"],
        )

    def test_blank_request_returns_422(self):
        resp = self.client.post(
            "/api/workflow/run",
            json={
                "repository_url": "   ",
                "documentation_url": "https://example.com",
                "integration_requirement": "test",
            },
        )
        self.assertEqual(resp.status_code, 422)

    def test_invalid_repository_url_returns_failed_stage_and_skips_rest(self):
        payload = {
            "repository_url": "https://gitlab.com/not/github",
            "documentation_url": "https://petstore.swagger.io/v2/swagger.json",
            "integration_requirement": "Integrate API",
        }
        with patch(
            "app.workflow.nodes.run_repository_analysis",
            side_effect=InvalidRepositoryURLError("Only github.com URLs are supported."),
        ):
            resp = self.client.post("/api/workflow/run", json=payload)

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["success"])
        self.assertEqual(data["workflow_status"], "failed")
        self.assertEqual(
            [s["status"] for s in data["stage_status"]],
            ["failed", "skipped", "skipped", "skipped"],
        )

    def test_invalid_documentation_url_preserves_repo_and_fails_doc_stage(self):
        payload = {
            "repository_url": "https://github.com/facebook/create-react-app",
            "documentation_url": "file:///etc/passwd",
            "integration_requirement": "Integrate API",
        }
        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=_mock_repo_result()),
            patch(
                "app.workflow.nodes.run_documentation_analysis",
                side_effect=InvalidDocumentationURLError("Only HTTP/HTTPS URLs are permitted."),
            ),
        ):
            resp = self.client.post("/api/workflow/run", json=payload)

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["success"])
        self.assertIsNotNone(data["repository_analysis"])
        self.assertIsNone(data["documentation_analysis"])
        self.assertEqual(
            [s["status"] for s in data["stage_status"]],
            ["completed", "failed", "skipped", "skipped"],
        )

    def test_planning_gemini_failure_preserves_both_analyses(self):
        payload = _sample_workflow_request().model_dump()
        with (
            patch("app.workflow.nodes.run_repository_analysis", return_value=_mock_repo_result()),
            patch("app.workflow.nodes.run_documentation_analysis", return_value=_mock_doc_result()),
            patch(
                "app.workflow.nodes.generate_integration_plan_with_gemini",
                side_effect=GeminiAnalysisError("Gemini service failed."),
            ),
        ):
            resp = self.client.post("/api/workflow/run", json=payload)

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["success"])
        self.assertIsNotNone(data["repository_analysis"])
        self.assertIsNotNone(data["documentation_analysis"])
        self.assertIsNone(data["integration_plan"])
        self.assertEqual(
            [s["status"] for s in data["stage_status"]],
            ["completed", "completed", "failed", "skipped"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
