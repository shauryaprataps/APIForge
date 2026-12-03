# APIForge AI

**Autonomous API Architecture & Integration Planning Assistant powered by Google Gemini and LangGraph.**

APIForge AI analyzes a public GitHub repository alongside external API documentation (OpenAPI, Swagger, or HTML docs) and a developer's natural-language goal to produce a grounded implementation plan, complete source files, and unified diffs for manual code review.

> **Product Boundary (Review-Only Code Generation):** APIForge AI displays generated source files and unified diffs inside the developer dashboard for human review. It **never** modifies local repository files automatically, executes generated code, commits changes, opens pull requests, or deploys integrations.

---

## 1. Problem Statement

Integrating an unfamiliar third-party API into an existing production repository typically requires hours of manual context switching:

- **Codebase Discovery:** Developers must locate existing HTTP clients, routing files, state containers, framework conventions, and dependency manifests across unfamiliar directory trees.
- **Documentation Comprehension:** External APIs expose sprawling OpenAPI/Swagger specs or inconsistent HTML documentation pages, making endpoint selection, authentication schemes, parameter locations, and response schemas error-prone.
- **Unverified AI Snippets:** Generic chat prompts frequently hallucinate file paths, invent API endpoints or response fields, miss repository conventions, and produce copy-paste code that conflicts with existing files.

---

## 2. Solution

**APIForge AI** replaces ad-hoc prompting with a structured, grounded multi-agent pipeline:

1. Clones the target public repository into an isolated local workspace and runs a deterministic structural and dependency scanner with secret redaction.
2. Safely fetches and parses the external API specification (or HTML docs) with SSRF/DNS-rebinding protections and extracts normalized endpoints, authentication requirements, and schemas.
3. Synthesizes both grounded artifacts into an ordered integration roadmap where every referenced file, endpoint, parameter, and response field is validated against scanned facts.
4. Generates complete files and unified diffs against actual repository files, statically inspecting HTTP client calls before presenting the diffs to the developer for review.

---

## 3. Key Features

- **Repository Analysis Agent:** Shallow-clones public `github.com` repositories into bounded workspaces, detects languages (`JavaScript`, `TypeScript`, `Python`, HTML/CSS/SCSS), frameworks (e.g., `React`, `Next.js`, `FastAPI`, `Express`), package managers, and dependencies, filters binaries/credentials, redacts secrets, and builds architectural summaries grounded strictly in scanned files.
- **API Documentation Analysis Agent:** Fetches public HTTP/HTTPS specs safely using DNS-pinned sockets, parses **OpenAPI 3.0**, **OpenAPI 3.1**, **Swagger 2.0** (JSON/YAML), and HTML documentation (`BeautifulSoup4`), resolves safe local `$ref` pointers (rejecting external `$ref`s and bounding recursion), and grounds Gemini endpoint recommendations against parsed endpoints.
- **Grounded Integration Planning Agent:** Maps repository structure and parsed API metadata to the developer's natural-language requirement, validating all modified file paths against the scanned repository tree and all selected endpoints/parameters/response fields against the parsed API specification.
- **LangGraph Workflow Orchestration:** Coordinates all four stages sequentially (`repository_analysis` → `documentation_analysis` → `integration_planning` → `code_generation`) using a typed `StateGraph` with conditional failure routing that skips downstream stages safely and preserves partial upstream outputs.
- **Code Generation Agent & Unified Diffs:** Produces full file contents (`create` / `modify`), unified git-style diffs (`difflib`) computed against actual cloned files, path-traversal checks, and static HTTP call inspection (`fetch` / `axios` / client methods) with explicit warnings for dynamically assembled URLs.
- **Developer-Controlled React Dashboard:** Interactive workspace built with React, Vite, Tailwind CSS, and Axios featuring dependency-aware input invalidation, in-memory navigation session preservation, unified diff inspection, copy controls, and workflow stage tracking.

---

## 4. Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite Dashboard<br/>(NewIntegrationPage / Axios)"] -->|"REST JSON"| API["FastAPI Backend<br/>(backend/app/main.py)"]
    API -->|"Standalone Stage Routes"| Agents["Independent Agent Endpoints"]
    API -->|"POST /api/workflow/run"| Graph["LangGraph StateGraph<br/>(4 Sequential Nodes)"]

    Graph --> N1["1. Repository Analysis<br/>GitPython + Scanner + Gemini"]
    N1 --> N2["2. Documentation Analysis<br/>Pinned-IP Fetcher + OpenAPI/HTML Parser + Gemini"]
    N2 --> N3["3. Integration Planning<br/>Grounded Roadmap + Gemini"]
    N3 --> N4["4. Code Generation<br/>Diffs + Static Endpoint Check + Gemini"]
```

- **Execution Modes:** Developers can run the full 4-stage pipeline in one click via `POST /api/workflow/run`, or trigger analysis (`POST /api/repository/analyze` + `POST /api/documentation/analyze`), planning (`POST /api/integration/plan`), and code generation (`POST /api/code-generation/generate`) step-by-step from the UI.
- **Session Consistency:** The frontend tracks normalized input snapshots (`repositoryUrl`, `documentationUrl`, `requirements`) per stage result so changing inputs invalidates only dependent downstream artifacts while keeping `NewIntegrationPage` mounted across sidebar navigation (`Overview`, `New Integration`, `Integration History`, `Settings`).

---

## 5. Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, Vite 7, Tailwind CSS 3, Axios, Lucide React |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, python-dotenv, GitPython, Requests, urllib3, BeautifulSoup4, PyYAML |
| **AI & Orchestration** | Google Gemini API (`google-genai`), LangGraph (`langgraph`), `langchain-google-genai` |
| **Testing** | Python `unittest` & `unittest.mock`, FastAPI `TestClient`, local mocked HTTP & Gemini fixtures |

---

## 6. End-to-End Workflow Explanation

1. **Developer Input:** Enter a public `https://github.com/owner/repository` URL, a public `http://` or `https://` API documentation / OpenAPI spec URL, and a natural-language integration requirement.
2. **Repository Analysis:** `github_service.clone_public_repository()` clones the repository (`depth=1`, `single_branch=True`, `no_tags=True`) into `workspaces/`. `repository_scanner.scan_repository()` extracts manifests, frameworks, file roles, and secret-sanitized snippets, which Gemini summarizes while grounding paths to scanned files.
3. **API Documentation Analysis:** `documentation_fetcher.fetch_documentation()` resolves DNS once, pins TCP connections to validated public IPs across every redirect hop, enforces size/timeout limits, and detects OpenAPI/Swagger JSON/YAML or HTML. `openapi_parser` or `documentation_parser` extracts endpoints and schemas, which Gemini ranks against the integration requirement.
4. **Integration Planning:** `planning_agent.generate_integration_plan_with_gemini()` consumes both analyses and generates ordered implementation steps, `files_to_create`, `files_to_modify`, `dependencies_to_install`, `validation_criteria`, and `security_considerations`, verified against scanned paths and parsed endpoints.
5. **Code Generation & Developer Review:** `code_generation_agent.generate_code_with_gemini()` reads original target files for `modify` actions, generates complete source files and unified diffs, validates declared/extracted HTTP endpoint calls, and returns read-only results to the dashboard for human review.

---

## 7. Screenshots

No binary screenshot assets are committed to the repository yet. Below are the primary views implemented in `frontend/src/`:

- **Overview Dashboard Placeholder (`OverviewPage`):** Displays backend connection health (`BackendStatusBadge`), platform subsystem readiness (`/api/status`), MVP counters, and a `Start New Integration` CTA.
- **New Integration & Workflow Progress Placeholder (`NewIntegrationPage` + `WorkflowProgress`):** Form inputs for GitHub URL, Documentation URL, and Integration Requirements with `Analyze Integration Inputs` and `Run Complete Workflow` actions plus a 4-stage LangGraph progress grid.
- **Analysis, Plan & Code Diff Review Placeholder (`RepositoryAnalysisResults`, `DocumentationAnalysisResults`, `IntegrationPlanResults`, `CodeGenerationResults`):** Collapsible endpoint and dependency lists, step-by-step roadmap cards, syntax-highlighted generated source viewer, unified diff panel, and static analysis warnings.

---

## 8. Project Structure

```text
apiforge-ai/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                        # FastAPI app, CORS, exception handlers, API routes
│   │   ├── config.py                      # Pydantic Settings & resource/workspace bounds
│   │   ├── agents/
│   │   │   ├── repository_agent.py        # Repository Analysis Agent + grounding filter
│   │   │   ├── documentation_agent.py     # API Documentation Agent + endpoint grounding
│   │   │   ├── planning_agent.py          # Integration Planning Agent + path/field grounding
│   │   │   └── code_generation_agent.py   # Code Generation Agent + diffs + HTTP call inspection
│   │   ├── workflow/
│   │   │   ├── state.py                   # Typed WorkflowState & stage keys
│   │   │   ├── nodes.py                   # 4 LangGraph stage nodes + safe error mapping
│   │   │   └── graph.py                   # StateGraph conditional routing & runner
│   │   ├── services/
│   │   │   ├── github_service.py          # GitHub URL validator & shallow clone manager
│   │   │   ├── repository_scanner.py      # Deterministic manifest/framework/file scanner
│   │   │   ├── documentation_fetcher.py   # SSRF-safe, DNS-pinned HTTP(S) fetcher
│   │   │   ├── openapi_parser.py          # OpenAPI 3.0/3.1 & Swagger 2.0 parser
│   │   │   └── documentation_parser.py    # Heuristic BeautifulSoup4 HTML doc parser
│   │   ├── models/
│   │   │   ├── responses.py               # Root, Health, Status, Error schemas
│   │   │   ├── repository.py              # RepositoryAnalyzeRequest / Response schemas
│   │   │   ├── api_documentation.py       # DocumentationAnalyzeRequest / Response schemas
│   │   │   ├── integration_plan.py        # IntegrationPlanRequest / Response schemas
│   │   │   ├── code_generation.py         # CodeGenerationRequest / Response + POSIX path guards
│   │   │   └── workflow.py                # WorkflowRunRequest / Response / StageStatus
│   │   └── utils/
│   │       ├── __init__.py
│   │       ├── file_filters.py            # Directory/extension/size filters & secret redaction
│   │       └── rate_limiter.py            # In-memory per-IP rate & concurrency guard
│   ├── tests/
│   │   ├── test_repository_analysis.py    # Milestone 2 offline unit & route tests (18 tests)
│   │   ├── test_documentation_analysis.py # Milestone 3 offline unit & route tests (14 tests)
│   │   ├── test_documentation_fetcher.py  # Phase 1 SSRF & DNS-rebinding regression tests (10 tests)
│   │   ├── test_integration_planning.py   # Milestone 4 planning & grounding tests (15 tests)
│   │   ├── test_workflow.py               # Milestone 5 LangGraph orchestration tests (12 tests)
│   │   ├── test_code_generation.py        # Milestone 6 codegen, diffs & endpoint checks (21 tests)
│   │   └── test_deployment_readiness.py   # CORS, rate-limit, concurrency & workspace pruning (7 tests)
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── common/BackendStatusBadge.jsx
│   │   │   ├── integration/
│   │   │   │   ├── CodeGenerationResults.jsx
│   │   │   │   ├── DocumentationAnalysisResults.jsx
│   │   │   │   ├── IntegrationPlanResults.jsx
│   │   │   │   ├── RepositoryAnalysisResults.jsx
│   │   │   │   └── WorkflowProgress.jsx
│   │   │   ├── layout/{Sidebar.jsx,TopBar.jsx}
│   │   │   └── overview/{DocumentationModal.jsx,MetricCard.jsx}
│   │   ├── pages/{NewIntegrationPage.jsx,OverviewPage.jsx,PlaceholderPage.jsx}
│   │   ├── services/api.js                # Axios client targeting VITE_API_BASE_URL
│   │   ├── App.jsx
│   │   ├── index.css
│   │   └── main.jsx
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   ├── vercel.json                        # Vercel SPA rewrite configuration
│   └── vite.config.js
├── workspaces/
│   └── .gitkeep                           # Runtime directory for shallow repository clones
├── .gitignore
├── render.yaml                            # Render Web Service deployment configuration
└── README.md
```

---

## 9. Installation & Setup

### Prerequisites
- **Python 3.11+** (tested on Python 3.12)
- **Git** installed and accessible on `PATH` (for live repository cloning)
- **Node.js 18+** and **npm**
- A **Google Gemini API key** (for live AI requests; backend tests run completely offline without one)

### Backend Setup

**Windows PowerShell:**
```powershell
cd apiforge-ai\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cd apiforge-ai/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` locally and replace the placeholder in `GEMINI_API_KEY` with your Gemini API key. Never commit `.env` (already excluded by `.gitignore`).

### Frontend Setup

**Windows PowerShell:**
```powershell
cd apiforge-ai\frontend
npm install
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cd apiforge-ai/frontend
npm install
cp .env.example .env
```

---

## 10. Environment Variable Reference

### Backend (`backend/.env` from `backend/.env.example`)

| Variable | Description | Default |
|---|---|---|
| `APP_NAME` | Service display name | `APIForge AI` |
| `ENVIRONMENT` | Runtime environment identifier | `development` |
| `DEBUG` | Enable debug mode | `false` |
| `HOST` | Uvicorn bind host | `127.0.0.1` |
| `PORT` | Uvicorn bind port | `8000` |
| `ALLOWED_ORIGINS` | Comma-separated or JSON array of allowed CORS origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `GEMINI_API_KEY` | Google Gemini API key (`SecretStr`, masked from serialization) | *(placeholder in `.env.example`)* |
| `GEMINI_MODEL` | Gemini model identifier | `gemini-3.5-flash-lite` |
| `GIT_CLONE_TIMEOUT_SECONDS` | Shallow clone timeout (5–300s) | `60` |
| `MAX_REPO_SIZE_MB` | Maximum cloned repository size (1–1000 MB) | `150` |
| `MAX_SCANNED_FILES` | Maximum files scanned per repository (10–5000) | `500` |
| `MAX_FILE_SIZE_BYTES` | Maximum individual source file read size | `102400` |
| `MAX_AI_FILES` | Maximum snippet count included in Gemini context | `50` |
| `MAX_AI_CONTEXT_CHARS` | Maximum total snippet character budget | `60000` |
| `DOC_FETCH_TIMEOUT_SECONDS` | Documentation HTTP read timeout | `15` |
| `DOC_MAX_RESPONSE_BYTES` | Maximum fetched documentation payload size (bytes) | `2097152` |
| `DOC_MAX_REDIRECTS` | Maximum followed HTTP redirects | `5` |
| `DOC_MAX_TEXT_CHARS` | Maximum documentation text sent to Gemini | `60000` |
| `DOC_MAX_ENDPOINTS` | Maximum extracted API endpoints | `100` |
| `DOC_MAX_EXAMPLES_PER_ENDPOINT` | Maximum response examples per endpoint | `5` |
| `DOC_MAX_SCHEMA_DEPTH` | Maximum recursive schema `$ref` expansion depth | `5` |
| `CODEGEN_MAX_FILES` | Maximum generated files per request | `10` |
| `CODEGEN_MAX_FILE_CHARS` | Maximum characters per generated file | `50000` |
| `CODEGEN_MAX_TOTAL_CHARS` | Maximum combined generated characters per request | `150000` |
| `WORKSPACE_DIR` | Restricted root for temporary repository clones (validated inside `apiforge-ai/workspaces`) | `workspaces` |

### Frontend (`frontend/.env` from `frontend/.env.example`)

| Variable | Description | Default |
|---|---|---|
| `VITE_API_BASE_URL` | Base URL for backend API requests | `http://localhost:8000` |

---

## 11. Running the Application

Start backend and frontend in separate terminals:

**Terminal 1 — FastAPI Backend (Windows PowerShell):**
```powershell
cd apiforge-ai\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- API Base URL: `http://127.0.0.1:8000`
- Swagger OpenAPI Docs: `http://127.0.0.1:8000/docs`

**Terminal 2 — Vite React Frontend:**
```powershell
cd apiforge-ai\frontend
npm run dev
```
- Dashboard URL: `http://localhost:5173`

*(To create a production frontend bundle, run `npm run build` in `apiforge-ai/frontend`.)*

---

## 12. API Endpoint Reference

| Method | Path | Request Model / Body | Response Model | Purpose |
|---|---|---|---|---|
| `GET` | `/` | — | `RootResponse` | Basic service greeting & status |
| `GET` | `/health` | — | `HealthResponse` | Readiness & frontend connection probe |
| `GET` | `/api/status` | — | `StatusResponse` | Reports `backend`, `ai_engine`, and `workflow` status without exposing credentials |
| `POST` | `/api/repository/analyze` | `RepositoryAnalyzeRequest` (`github_url`) | `RepositoryAnalysisResponse` | Clone, scan, and analyze a public GitHub repo |
| `POST` | `/api/documentation/analyze` | `DocumentationAnalyzeRequest` (`documentation_url`, `integration_requirement`) | `DocumentationAnalysisResponse` | Fetch, parse, and analyze API docs or OpenAPI specs |
| `POST` | `/api/integration/plan` | `IntegrationPlanRequest` (`repository_analysis`, `documentation_analysis`, `integration_requirement`) | `IntegrationPlanResponse` | Generate a grounded implementation roadmap |
| `POST` | `/api/code-generation/generate` | `CodeGenerationRequest` (`repository_analysis`, `documentation_analysis`, `integration_plan`, `integration_requirement`) | `CodeGenerationResponse` | Generate complete source files & unified diffs |
| `POST` | `/api/workflow/run` | `WorkflowRunRequest` (`repository_url`, `documentation_url`, `integration_requirement`) | `WorkflowResponse` | Execute all 4 LangGraph stages sequentially |

---

## 13. Running Backend Tests

All backend tests run deterministically offline without a Gemini API key or external Git clones.

**Windows PowerShell:**
```powershell
cd apiforge-ai\backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**macOS / Linux:**
```bash
cd apiforge-ai/backend
.venv/bin/python -m unittest discover -s tests -v
```

Current backend regression suite coverage: **97 unit and route tests across 7 test modules**:
- `test_repository_analysis.py` (18 tests)
- `test_documentation_analysis.py` (14 tests)
- `test_documentation_fetcher.py` (10 tests)
- `test_integration_planning.py` (15 tests)
- `test_workflow.py` (12 tests)
- `test_code_generation.py` (21 tests)
- `test_deployment_readiness.py` (7 tests)

---

## 14. Security Considerations & Controls

- **Public Repository URL Validation:** Rejects non-HTTPS URLs, non-`github.com` hosts, embedded credentials, query parameters, fragments, `..` traversal, and non-root paths.
- **Repository Isolation & Bounds:** Enforces `WORKSPACE_DIR` containment inside `apiforge-ai/workspaces`, performs shallow single-branch no-tag clones (`GIT_TERMINAL_PROMPT=0`), enforces clone timeouts (`GIT_CLONE_TIMEOUT_SECONDS`) and repository byte caps (`MAX_REPO_SIZE_MB`), and deletes partial or failed clone directories cleanly.
- **Sensitive File Filtering & Secret Redaction:** Skips dependency/build directories (`node_modules`, `.venv`, `.git`, `dist`, `build`), sensitive files (`.env*`, `credentials.json`, `service-account*.json`, key extensions, lockfiles), binaries/null-byte payloads, and symlinks; redacts PEM private keys, API tokens, and hardcoded secrets before passing source snippets to Gemini.
- **SSRF & DNS-Rebinding TOCTOU Defense:** Validates HTTP/HTTPS documentation targets, blocks loopback, RFC1918 private networks, link-local cloud metadata (`169.254.169.254`, `metadata.google.internal`), and IPv4-mapped IPv6 addresses, disables proxy environment inheritance (`trust_env=False`), pins sockets strictly to already-validated public IPs via `_PinnedIPHTTPAdapter` while keeping original `Host` header, TLS SNI, and hostname verification intact, and re-validates every redirect hop.
- **Parser & Prompt Safeguards:** Disables external `$ref` loading in OpenAPI specs, caps schema recursion/endpoint/response byte sizes, wraps untrusted repository and documentation content inside explicit XML-style data tags, masks `GEMINI_API_KEY` via Pydantic `SecretStr` and sanitized exception handlers, validates generated file paths as safe relative POSIX paths, and statically inspects generated HTTP client calls (`fetch` / `axios`) against grounded endpoints while flagging dynamic URL constructions with explicit warnings.

---

## 15. Known Limitations & Scope Notes

- **Review-Only Output:** Generated code and unified diffs are never written back into repositories automatically, executed, or validated with automated builds/test runners.
- **Static Endpoint Inspection Scope:** Endpoint verification in generated source uses comment-aware pattern scanning rather than full JS/TS/Python AST execution; dynamically built URLs produce explicit verification warnings instead of false guarantees.
- **Placeholder Navigation Views:** `Integration History` and `Settings` pages currently render placeholder views; workflow sessions are preserved in browser memory while the tab remains open rather than persisted to a database or `localStorage`.
- **HTML Docs Heuristic Extraction:** Non-OpenAPI HTML documentation extraction relies on conservative heuristic text and code-block patterns and yields structured warnings when formal specs are unavailable.
