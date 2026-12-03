"""Focused automated test suite for Milestone 4 (Integration Planning Agent)."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from google.genai.errors import APIError
from pydantic import ValidationError

from app.agents.planning_agent import (
    GeminiRateLimitError,
    InsufficientAnalysisDataError,
    PlanGroundingError,
    _GeminiImplementationStep,
    _GeminiPlanPayload,
    _GeminiSelectedEndpoint,
    generate_integration_plan_with_gemini,
    ground_integration_plan,
)
from app.agents.repository_agent import GeminiAnalysisError
from app.config import Settings
from app.main import app
from app.models.api_documentation import (
    APIEndpoint,
    APIParameter,
    APIResponseSpec,
    DocumentationAnalysisResponse,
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


def _sample_repo_analysis() -> RepositoryAnalysisResponse:
    return RepositoryAnalysisResponse(
        repository_name="sample-react-app",
        repository_url="https://github.com/example/sample-react-app",
        frameworks=["React", "Vite"],
        languages=["JavaScript"],
        package_manager="npm",
        dependencies=["react", "react-dom"],
        important_files=[
            ImportantFile(path="package.json", purpose="Project manifest"),
            ImportantFile(path="src/App.jsx", purpose="Root component"),
            ImportantFile(path="src/main.jsx", purpose="Application bootstrap"),
        ],
        architecture_summary="Standard React + Vite client application under src/.",
        existing_api_patterns=[],
        recommended_integration_files=[
            RecommendedIntegrationFile(
                path="src/App.jsx",
                action="modify",
                reason="Render users table in main app view",
            ),
            RecommendedIntegrationFile(
                path="src/services/usersApi.js",
                action="create",
                reason="Isolate external API calls",
            ),
        ],
        integration_considerations=[],
        analysis_status="completed",
    )


def _sample_doc_analysis() -> DocumentationAnalysisResponse:
    return DocumentationAnalysisResponse(
        documentation_url="https://api.example.com/openapi.json",
        api_title="Users Directory API",
        api_description="Public users endpoint",
        api_version="1.0.0",
        documentation_format="openapi_json",
        base_urls=["https://api.example.com"],
        authentication=[],
        endpoints=[
            APIEndpoint(
                path="/users",
                method="GET",
                summary="Fetch all users",
                parameters=[
                    APIParameter(
                        name="limit",
                        location="query",
                        required=False,
                        schema_type="integer",
                    )
                ],
                responses=[
                    APIResponseSpec(
                        status_code="200",
                        description="List of users",
                        schema_summary="array<{ id: integer, name: string, email: string, address: { city: string } }>",
                    )
                ],
                extraction_confidence="high",
            )
        ],
        recommended_endpoints=[],
        integration_requirements_analysis="GET /users provides name, email, and city.",
        integration_considerations=[],
        extraction_warnings=[],
        analysis_status="completed",
    )


def _sample_request() -> IntegrationPlanRequest:
    return IntegrationPlanRequest(
        repository_analysis=_sample_repo_analysis(),
        documentation_analysis=_sample_doc_analysis(),
        integration_requirement="Fetch users and display name, email, and city in a table.",
    )


class TestMilestone4PydanticModels(unittest.TestCase):
    """Section 6A: Pydantic schema validation tests."""

    def test_valid_plan_models_accepted(self):
        plan = IntegrationPlanResponse(
            success=True,
            integration_summary="Add users API service and table component.",
            selected_endpoints=[
                SelectedEndpoint(
                    method="GET",
                    path="/users",
                    purpose="Fetch users",
                    parameters=["limit"],
                    response_fields=["name", "email", "city"],
                )
            ],
            implementation_steps=[
                ImplementationStep(
                    step_number=1,
                    title="Create users API service",
                    description="Create a service module using fetch.",
                    action="create",
                    file_path="src/services/usersApi.js",
                    purpose="Separate API logic",
                    rationale="Matches React service architecture",
                    dependencies=[],
                    implementation_details=["Use GET /users"],
                )
            ],
            files_to_create=["src/services/usersApi.js"],
            files_to_modify=["src/App.jsx"],
            dependencies_to_install=[],
            validation_criteria=["Verify users render in table"],
            security_considerations=["Validate response shape"],
            assumptions=[],
            warnings=[],
            estimated_complexity="low",
        )
        self.assertEqual(plan.estimated_complexity, "low")

    def test_missing_required_fields_rejected(self):
        with self.assertRaises(ValidationError):
            IntegrationPlanResponse()  # type: ignore[call-arg]

        with self.assertRaises(ValidationError):
            ImplementationStep(step_number=1, title="Incomplete step")  # type: ignore[call-arg]

        with self.assertRaises(ValidationError):
            IntegrationPlanRequest(
                repository_analysis=_sample_repo_analysis(),
                documentation_analysis=_sample_doc_analysis(),
                integration_requirement="   ",
            )

    def test_invalid_action_complexity_method_and_extra_fields_rejected(self):
        with self.assertRaises(ValidationError):
            ImplementationStep(
                step_number=1,
                title="Bad action",
                description="Invalid",
                action="delete",  # type: ignore[arg-type]
                purpose="Test",
                rationale="Test",
            )

        with self.assertRaises(ValidationError):
            IntegrationPlanResponse(
                integration_summary="Bad complexity",
                estimated_complexity="extreme",  # type: ignore[arg-type]
            )

        with self.assertRaises(ValidationError):
            SelectedEndpoint(
                method="FETCH",  # type: ignore[arg-type]
                path="/users",
                purpose="Invalid HTTP method",
            )

        with self.assertRaises(ValidationError):
            IntegrationPlanResponse(
                integration_summary="Extra field rejected",
                unexpected_extra="nope",  # type: ignore[call-arg]
            )


class TestMilestone4Grounding(unittest.TestCase):
    """Section 6B: Strict file, endpoint, parameter, field, and dependency grounding."""

    def test_valid_grounding_and_filtering_of_ungrounded_items(self):
        req = _sample_request()
        raw = _GeminiPlanPayload(
            integration_summary="Integrate users table.",
            selected_endpoints=[
                _GeminiSelectedEndpoint(
                    method="GET",
                    path="/users",
                    purpose="Fetch users",
                    parameters=["limit", "invented_param"],
                    response_fields=["name", "email", "city", "secret_ssn"],
                ),
                _GeminiSelectedEndpoint(
                    method="POST",
                    path="/users",
                    purpose="Wrong method",
                ),
                _GeminiSelectedEndpoint(
                    method="GET",
                    path="/nonexistent",
                    purpose="Absent endpoint",
                ),
            ],
            implementation_steps=[
                _GeminiImplementationStep(
                    step_number=1,
                    title="Create API service",
                    description="Create client module",
                    action="create",
                    file_path="src/services/usersApi.js",
                    purpose="Fetch users",
                    rationale="Keep API calls modular",
                    dependencies=["react", "axios"],
                ),
                _GeminiImplementationStep(
                    step_number=2,
                    title="Update App component",
                    description="Render users table",
                    action="modify",
                    file_path="src/App.jsx",
                    purpose="Display table",
                    rationale="Root view",
                ),
                _GeminiImplementationStep(
                    step_number=3,
                    title="Modify nonexistent file",
                    description="Should be rejected",
                    action="modify",
                    file_path="src/DoesNotExist.jsx",
                    purpose="Invalid",
                    rationale="Invalid",
                ),
                _GeminiImplementationStep(
                    step_number=4,
                    title="Create under invented dir",
                    description="Should be rejected",
                    action="create",
                    file_path="invented_root/foo.js",
                    purpose="Invalid",
                    rationale="Invalid",
                ),
            ],
            files_to_create=["src/services/usersApi.js", "src/App.jsx"],
            files_to_modify=["src/App.jsx", "src/Unknown.jsx"],
            dependencies_to_install=["react", "axios"],
            validation_criteria=["Loading and error states render"],
            security_considerations=["Escape rendered text"],
            estimated_complexity="low",
        )

        plan = ground_integration_plan(raw, req)
        self.assertEqual(len(plan.selected_endpoints), 1)
        self.assertEqual(plan.selected_endpoints[0].parameters, ["limit"])
        self.assertEqual(plan.selected_endpoints[0].response_fields, ["name", "email", "city"])
        self.assertEqual(plan.files_to_create, ["src/services/usersApi.js"])
        self.assertEqual(plan.files_to_modify, ["src/App.jsx"])
        self.assertEqual(plan.dependencies_to_install, ["axios"])
        self.assertEqual(len(plan.implementation_steps), 2)
        self.assertTrue(any("undocumented parameter" in w.lower() for w in plan.warnings))
        self.assertTrue(any("undocumented response field" in w.lower() for w in plan.warnings))
        self.assertTrue(any("ungrounded file path" in w.lower() for w in plan.warnings))


class TestMilestone4PlanningAgent(unittest.TestCase):
    """Section 6C: Planning agent tests with mocked Gemini responses."""

    def test_valid_gemini_response_produces_valid_plan(self):
        req = _sample_request()
        settings = Settings(gemini_api_key="test-fake-key-for-unit-tests")
        mock_json = _GeminiPlanPayload(
            integration_summary="Implement GET /users integration in React.",
            selected_endpoints=[
                _GeminiSelectedEndpoint(
                    method="GET",
                    path="/users",
                    purpose="Fetch users",
                    parameters=["limit"],
                    response_fields=["name", "email", "city"],
                )
            ],
            implementation_steps=[
                _GeminiImplementationStep(
                    step_number=1,
                    title="Create API helper",
                    description="Create usersApi.js under src/services",
                    action="create",
                    file_path="src/services/usersApi.js",
                    purpose="API client",
                    rationale="Separation of concerns",
                    implementation_details=["Fetch /users and validate HTTP status"],
                ),
                _GeminiImplementationStep(
                    step_number=2,
                    title="Render users table",
                    description="Update App.jsx to render table with loading and error states",
                    action="modify",
                    file_path="src/App.jsx",
                    purpose="UI display",
                    rationale="Existing root entry point",
                ),
            ],
            files_to_create=["src/services/usersApi.js"],
            files_to_modify=["src/App.jsx"],
            dependencies_to_install=[],
            validation_criteria=["Table displays name, email, and city"],
            security_considerations=["Handle fetch errors safely"],
            estimated_complexity="low",
        ).model_dump_json()

        mock_resp = MagicMock()
        mock_resp.text = mock_json

        with patch("app.agents.planning_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = mock_resp
            plan = generate_integration_plan_with_gemini(req, settings)

        self.assertTrue(plan.success)
        self.assertEqual(len(plan.implementation_steps), 2)
        self.assertEqual(plan.selected_endpoints[0].path, "/users")

    def test_malformed_json_raises_gemini_analysis_error(self):
        req = _sample_request()
        settings = Settings(gemini_api_key="test-fake-key-for-unit-tests")
        mock_resp = MagicMock()
        mock_resp.text = "{not valid json"

        with patch("app.agents.planning_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = mock_resp
            with self.assertRaises(GeminiAnalysisError):
                generate_integration_plan_with_gemini(req, settings)

    def test_all_hallucinated_endpoints_raises_grounding_error(self):
        req = _sample_request()
        settings = Settings(gemini_api_key="test-fake-key-for-unit-tests")
        mock_json = _GeminiPlanPayload(
            integration_summary="Bad plan",
            selected_endpoints=[
                _GeminiSelectedEndpoint(method="GET", path="/hallucinated", purpose="Fake")
            ],
            implementation_steps=[
                _GeminiImplementationStep(
                    step_number=1,
                    title="Modify App",
                    description="Use fake endpoint",
                    action="modify",
                    file_path="src/App.jsx",
                    purpose="UI",
                    rationale="Root",
                )
            ],
        ).model_dump_json()

        mock_resp = MagicMock()
        mock_resp.text = mock_json
        with patch("app.agents.planning_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = mock_resp
            with self.assertRaises(PlanGroundingError):
                generate_integration_plan_with_gemini(req, settings)

    def test_all_hallucinated_files_raises_grounding_error(self):
        req = _sample_request()
        settings = Settings(gemini_api_key="test-fake-key-for-unit-tests")
        mock_json = _GeminiPlanPayload(
            integration_summary="Bad files",
            selected_endpoints=[],
            implementation_steps=[
                _GeminiImplementationStep(
                    step_number=1,
                    title="Modify missing file",
                    description="Fake file",
                    action="modify",
                    file_path="src/FakePage.jsx",
                    purpose="UI",
                    rationale="None",
                )
            ],
        ).model_dump_json()

        mock_resp = MagicMock()
        mock_resp.text = mock_json
        with patch("app.agents.planning_agent.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = mock_resp
            with self.assertRaises(PlanGroundingError):
                generate_integration_plan_with_gemini(req, settings)

    def test_insufficient_analysis_raises_error(self):
        empty_repo = _sample_repo_analysis().model_copy(
            update={"important_files": [], "recommended_integration_files": []}
        )
        req = IntegrationPlanRequest(
            repository_analysis=empty_repo,
            documentation_analysis=_sample_doc_analysis(),
            integration_requirement="Fetch users",
        )
        with self.assertRaises(InsufficientAnalysisDataError):
            generate_integration_plan_with_gemini(req, Settings(gemini_api_key="test-key"))

    def test_gemini_rate_limit_and_failure_handled(self):
        req = _sample_request()
        settings = Settings(gemini_api_key="test-fake-key-for-unit-tests")
        err_429 = APIError(429, {"error": {"message": "Rate limit exceeded"}}, None)
        with (
            patch("app.agents.planning_agent.time.sleep"),
            patch("app.agents.planning_agent.genai.Client") as mock_client,
        ):
            mock_client.return_value.models.generate_content.side_effect = err_429
            with self.assertRaises(GeminiRateLimitError):
                generate_integration_plan_with_gemini(req, settings)


class TestMilestone4APIEndpoint(unittest.TestCase):
    """Section 6D: FastAPI POST /api/integration/plan endpoint tests."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_valid_plan_endpoint(self):
        payload = _sample_request().model_dump()
        mock_plan = IntegrationPlanResponse(
            success=True,
            integration_summary="Plan ready",
            selected_endpoints=[
                SelectedEndpoint(method="GET", path="/users", purpose="List users")
            ],
            implementation_steps=[
                ImplementationStep(
                    step_number=1,
                    title="Update App",
                    description="Add table",
                    action="modify",
                    file_path="src/App.jsx",
                    purpose="Display users",
                    rationale="Root component",
                )
            ],
            files_to_modify=["src/App.jsx"],
            estimated_complexity="low",
        )
        with patch(
            "app.main.generate_integration_plan_with_gemini", return_value=mock_plan
        ):
            resp = self.client.post("/api/integration/plan", json=payload)

        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["success"])
        self.assertEqual(resp.json()["files_to_modify"], ["src/App.jsx"])

    def test_invalid_payload_returns_422(self):
        resp = self.client.post("/api/integration/plan", json={"integration_requirement": "hi"})
        self.assertEqual(resp.status_code, 422)

    def test_insufficient_analysis_returns_400(self):
        payload = _sample_request().model_dump()
        payload["repository_analysis"]["important_files"] = []
        payload["repository_analysis"]["recommended_integration_files"] = []
        resp = self.client.post("/api/integration/plan", json=payload)
        self.assertEqual(resp.status_code, 400)

    def test_grounding_failure_returns_422(self):
        payload = _sample_request().model_dump()
        with patch(
            "app.main.generate_integration_plan_with_gemini",
            side_effect=PlanGroundingError("Ungrounded endpoints"),
        ):
            resp = self.client.post("/api/integration/plan", json=payload)
        self.assertEqual(resp.status_code, 422)

    def test_gemini_failure_returns_502(self):
        payload = _sample_request().model_dump()
        with patch(
            "app.main.generate_integration_plan_with_gemini",
            side_effect=GeminiAnalysisError("Upstream Gemini failure"),
        ):
            resp = self.client.post("/api/integration/plan", json=payload)
        self.assertEqual(resp.status_code, 502)


if __name__ == "__main__":
    unittest.main(verbosity=2)
