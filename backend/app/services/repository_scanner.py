"""Repository structure, metadata, and source-code scanner."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import tomllib

from app.utils.file_filters import (
    ScanLimits,
    is_excluded_directory,
    is_excluded_file,
    read_safe_text_file,
)

LANGUAGE_BY_EXTENSION: dict[str, str] = {
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".py": "Python",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
}

UNSUPPORTED_EXTENSIONS: dict[str, str] = {
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
    ".swift": "Swift",
}

JS_FRAMEWORK_MAP: dict[str, str] = {
    "react": "React",
    "next": "Next.js",
    "vite": "Vite",
    "vue": "Vue.js",
    "nuxt": "Nuxt",
    "@angular/core": "Angular",
    "svelte": "Svelte",
    "express": "Express",
    "@nestjs/core": "NestJS",
    "fastify": "Fastify",
    "tailwindcss": "Tailwind CSS",
    "axios": "Axios",
    "react-router-dom": "React Router",
    "@tanstack/react-query": "TanStack Query",
    "@reduxjs/toolkit": "Redux Toolkit",
}

PYTHON_FRAMEWORK_MAP: dict[str, str] = {
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "pydantic": "Pydantic",
    "sqlalchemy": "SQLAlchemy",
    "langgraph": "LangGraph",
    "langchain": "LangChain",
}

CONFIG_FILENAMES: frozenset[str] = frozenset(
    {
        "package.json",
        "tsconfig.json",
        "jsconfig.json",
        "vite.config.js",
        "vite.config.ts",
        "next.config.js",
        "next.config.mjs",
        "next.config.ts",
        "tailwind.config.js",
        "tailwind.config.ts",
        "postcss.config.js",
        "requirements.txt",
        "pyproject.toml",
        "setup.py",
        "dockerfile",
    }
)


@dataclass
class SourceSnippet:
    """A sanitized, size-bounded source file snippet prepared for AI analysis."""

    path: str
    category: str
    content: str
    truncated: bool = False


@dataclass
class RepositoryScanResult:
    """Complete deterministic scan output passed to the Gemini analysis agent."""

    project_name: str
    project_description: str
    languages: list[str]
    frameworks: list[str]
    package_manager: str
    dependencies: list[str]
    important_directories: list[str]
    frontend_entry_points: list[str]
    backend_entry_points: list[str]
    api_service_files: list[str]
    config_files: list[str]
    react_components: list[str]
    routing_files: list[str]
    backend_route_files: list[str]
    model_schema_files: list[str]
    database_config_files: list[str]
    scanned_files: list[str]
    snippets: list[SourceSnippet]
    excluded_file_count: int = 0
    scan_truncated: bool = False
    unsupported_languages_detected: list[str] = field(default_factory=list)


def _detect_package_manager(repo_path: Path) -> str:
    """Detect the project's package manager from root lockfiles and manifests."""
    if (repo_path / "package.json").exists():
        if (repo_path / "pnpm-lock.yaml").exists():
            return "pnpm"
        if (repo_path / "yarn.lock").exists():
            return "yarn"
        if (repo_path / "bun.lockb").exists() or (repo_path / "bun.lock").exists():
            return "bun"
        return "npm"
    if (repo_path / "poetry.lock").exists():
        return "poetry"
    if (repo_path / "uv.lock").exists():
        return "uv"
    if (repo_path / "requirements.txt").exists() or (repo_path / "pyproject.toml").exists():
        return "pip"
    return "unknown"


def _parse_package_json(repo_path: Path, max_bytes: int) -> tuple[str | None, str | None, list[str], list[str]]:
    """Extract project name, description, dependencies, and JS frameworks from package.json."""
    pkg_file = repo_path / "package.json"
    if not pkg_file.is_file():
        return None, None, [], []

    raw = read_safe_text_file(pkg_file, max_bytes)
    if not raw:
        return None, None, [], []

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, None, [], []

    if not isinstance(data, dict):
        return None, None, [], []

    name = data.get("name") if isinstance(data.get("name"), str) else None
    description = (
        data.get("description") if isinstance(data.get("description"), str) else None
    )

    deps_dict = data.get("dependencies") if isinstance(data.get("dependencies"), dict) else {}
    dev_deps_dict = (
        data.get("devDependencies") if isinstance(data.get("devDependencies"), dict) else {}
    )

    all_dep_names = list(dict.fromkeys([*deps_dict.keys(), *dev_deps_dict.keys()]))
    frameworks: list[str] = []
    for dep, label in JS_FRAMEWORK_MAP.items():
        if dep in deps_dict or dep in dev_deps_dict:
            frameworks.append(label)

    return name, description, all_dep_names, frameworks


def _parse_python_manifests(
    repo_path: Path, max_bytes: int
) -> tuple[str | None, str | None, list[str], list[str]]:
    """Extract metadata and dependencies from requirements.txt and pyproject.toml."""
    name: str | None = None
    description: str | None = None
    deps: list[str] = []
    frameworks: list[str] = []

    req_file = repo_path / "requirements.txt"
    if req_file.is_file():
        raw = read_safe_text_file(req_file, max_bytes)
        if raw:
            for line in raw.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or stripped.startswith("-"):
                    continue
                pkg_name = re.split(r"[<>=!~\[\];\s]", stripped, maxsplit=1)[0].strip()
                if pkg_name:
                    deps.append(pkg_name)

    pyproject_file = repo_path / "pyproject.toml"
    if pyproject_file.is_file():
        raw = read_safe_text_file(pyproject_file, max_bytes)
        if raw:
            try:
                parsed = tomllib.loads(raw)
                project = parsed.get("project", {})
                if isinstance(project, dict):
                    if isinstance(project.get("name"), str):
                        name = project["name"]
                    if isinstance(project.get("description"), str):
                        description = project["description"]
                    proj_deps = project.get("dependencies", [])
                    if isinstance(proj_deps, list):
                        for item in proj_deps:
                            if isinstance(item, str):
                                pkg = re.split(r"[<>=!~\[\];\s]", item.strip(), maxsplit=1)[0]
                                if pkg:
                                    deps.append(pkg)
            except tomllib.TOMLDecodeError:
                pass

    unique_deps = list(dict.fromkeys(deps))
    lower_deps = {d.lower() for d in unique_deps}
    for pkg_key, label in PYTHON_FRAMEWORK_MAP.items():
        if pkg_key in lower_deps:
            frameworks.append(label)

    return name, description, unique_deps, frameworks


def _collect_repository_files(
    repo_path: Path, limits: ScanLimits
) -> tuple[list[str], list[str], int, bool]:
    """Walk repo_path respecting directory/file filters and max_scanned_files limit."""
    scanned_files: list[str] = []
    important_dirs: set[str] = set()
    excluded_count = 0
    truncated = False

    for root, dirs, files in os.walk(repo_path, topdown=True):
        # Prune excluded directories in-place so os.walk does not descend into them
        dirs[:] = sorted(d for d in dirs if not is_excluded_directory(d))

        rel_root = Path(root).relative_to(repo_path)
        if rel_root != Path(".") and len(rel_root.parts) <= 2:
            important_dirs.add(rel_root.as_posix())

        for filename in sorted(files):
            file_path = Path(root) / filename
            excluded, _ = is_excluded_file(file_path, limits.max_file_size_bytes)
            if excluded:
                excluded_count += 1
                continue

            if len(scanned_files) >= limits.max_scanned_files:
                truncated = True
                break

            rel_path = file_path.relative_to(repo_path).as_posix()
            scanned_files.append(rel_path)

        if truncated:
            break

    return scanned_files, sorted(important_dirs), excluded_count, truncated


def _classify_file(rel_path: str, content: str | None) -> tuple[str, int]:
    """Classify a scanned file into an architectural role and assign snippet priority."""
    lower = rel_path.lower()
    name = Path(rel_path).name.lower()
    text = content or ""

    if name in ("package.json", "requirements.txt", "pyproject.toml"):
        return "manifest", 100
    if name == "readme.md":
        return "documentation", 95
    if lower in (
        "src/main.jsx",
        "src/main.tsx",
        "src/index.js",
        "src/index.jsx",
        "src/index.tsx",
        "src/app.jsx",
        "src/app.tsx",
        "src/app.js",
        "index.html",
        "app/layout.tsx",
        "app/layout.jsx",
        "pages/_app.tsx",
        "pages/_app.jsx",
    ):
        return "frontend_entry", 90
    if lower in (
        "main.py",
        "app/main.py",
        "app.py",
        "server.js",
        "server.ts",
        "index.js",
        "manage.py",
        "wsgi.py",
        "asgi.py",
    ):
        return "backend_entry", 90
    if any(token in lower for token in ("/services/", "/api/", "apiclient", "http")):
        return "api_service", 85
    if name in CONFIG_FILENAMES:
        return "config", 80
    if any(token in lower for token in ("route", "router", "urls.py")):
        return "routing", 75
    if any(token in lower for token in ("/models/", "/schemas/")) or "BaseModel" in text:
        return "model_schema", 70
    if any(token in lower for token in ("database", "db.", "prisma", "alembic")):
        return "database_config", 70
    if lower.endswith((".jsx", ".tsx")) or (
        lower.endswith(".js") and ("/components/" in lower or "/pages/" in lower)
    ):
        return "react_component", 65
    if lower.endswith((".py", ".js", ".ts")):
        if "axios" in text or "fetch(" in text:
            return "api_service", 80
        if "@app." in text or "@router." in text or "APIRouter" in text:
            return "backend_route", 75
        return "source", 50
    return "other", 20


def scan_repository(
    repo_path: Path, repo_name_fallback: str, limits: ScanLimits
) -> RepositoryScanResult:
    """Scan a cloned repository and extract metadata, structure, and bounded snippets."""
    package_manager = _detect_package_manager(repo_path)
    pkg_name, pkg_desc, js_deps, js_frameworks = _parse_package_json(
        repo_path, limits.max_file_size_bytes
    )
    py_name, py_desc, py_deps, py_frameworks = _parse_python_manifests(
        repo_path, limits.max_file_size_bytes
    )

    scanned_files, important_dirs, excluded_count, scan_truncated = (
        _collect_repository_files(repo_path, limits)
    )

    detected_languages: list[str] = []
    unsupported_langs: list[str] = []
    frontend_entries: list[str] = []
    backend_entries: list[str] = []
    api_services: list[str] = []
    config_files: list[str] = []
    react_components: list[str] = []
    routing_files: list[str] = []
    backend_routes: list[str] = []
    model_schemas: list[str] = []
    database_configs: list[str] = []

    candidates: list[tuple[int, str, str, str]] = []
    readme_desc: str | None = None

    for rel_path in scanned_files:
        full_path = repo_path / rel_path
        ext = full_path.suffix.lower()

        if ext in LANGUAGE_BY_EXTENSION:
            lang = LANGUAGE_BY_EXTENSION[ext]
            if lang not in detected_languages:
                detected_languages.append(lang)
        elif ext in UNSUPPORTED_EXTENSIONS:
            u_lang = UNSUPPORTED_EXTENSIONS[ext]
            if u_lang not in unsupported_langs:
                unsupported_langs.append(u_lang)

        content = read_safe_text_file(full_path, limits.max_file_size_bytes)
        role, priority = _classify_file(rel_path, content)

        if rel_path.lower() == "readme.md" and content and not readme_desc:
            for line in content.splitlines():
                clean_line = line.strip()
                if clean_line and not clean_line.startswith("#") and not clean_line.startswith("!["):
                    readme_desc = clean_line[:240]
                    break

        if role == "frontend_entry":
            frontend_entries.append(rel_path)
        elif role == "backend_entry":
            backend_entries.append(rel_path)
        elif role == "api_service":
            api_services.append(rel_path)
        elif role == "config" or role == "manifest":
            config_files.append(rel_path)
        elif role == "react_component":
            react_components.append(rel_path)
        elif role == "routing":
            routing_files.append(rel_path)
        elif role == "backend_route":
            backend_routes.append(rel_path)
        elif role == "model_schema":
            model_schemas.append(rel_path)
        elif role == "database_config":
            database_configs.append(rel_path)

        if content is not None and priority >= 50:
            candidates.append((priority, rel_path, role, content))

    # Build bounded AI snippets sorted by architectural importance
    candidates.sort(key=lambda item: (-item[0], item[1]))
    snippets: list[SourceSnippet] = []
    total_chars = 0
    per_file_char_cap = 3500

    for _, rel_path, role, content in candidates:
        if len(snippets) >= limits.max_ai_files:
            break
        remaining = limits.max_ai_context_chars - total_chars
        if remaining <= 200:
            break

        max_slice = min(per_file_char_cap, remaining)
        truncated = len(content) > max_slice
        snippet_text = content[:max_slice]
        if truncated:
            snippet_text += "\n... [TRUNCATED]"

        snippets.append(
            SourceSnippet(
                path=rel_path,
                category=role,
                content=snippet_text,
                truncated=truncated,
            )
        )
        total_chars += len(snippet_text)

    if not detected_languages and unsupported_langs:
        languages = [f"Unsupported ({', '.join(unsupported_langs)})"]
    elif not detected_languages:
        languages = ["Unknown"]
    else:
        languages = detected_languages

    all_frameworks = list(dict.fromkeys([*js_frameworks, *py_frameworks]))
    all_deps = list(dict.fromkeys([*js_deps, *py_deps]))

    return RepositoryScanResult(
        project_name=pkg_name or py_name or repo_name_fallback,
        project_description=pkg_desc or py_desc or readme_desc or "",
        languages=languages,
        frameworks=all_frameworks,
        package_manager=package_manager,
        dependencies=all_deps,
        important_directories=important_dirs,
        frontend_entry_points=frontend_entries,
        backend_entry_points=backend_entries,
        api_service_files=api_services,
        config_files=config_files,
        react_components=react_components,
        routing_files=routing_files,
        backend_route_files=backend_routes,
        model_schema_files=model_schemas,
        database_config_files=database_configs,
        scanned_files=scanned_files,
        snippets=snippets,
        excluded_file_count=excluded_count,
        scan_truncated=scan_truncated,
        unsupported_languages_detected=unsupported_langs,
    )
