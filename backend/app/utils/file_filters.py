"""File filtering, size limits, and secret sanitization utilities."""

from dataclasses import dataclass
from pathlib import Path
import re

EXCLUDED_DIRECTORIES: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        "dist",
        "build",
        ".venv",
        "venv",
        "__pycache__",
        "coverage",
        ".next",
        "vendor",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".idea",
        ".vscode",
        "out",
        "target",
    }
)

EXCLUDED_FILENAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".htpasswd",
        "credentials.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "id_rsa",
        "id_ed25519",
        "id_dsa",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "pipfile.lock",
        "uv.lock",
        "cargo.lock",
        "composer.lock",
        "gemfile.lock",
    }
)

EXCLUDED_EXTENSIONS: frozenset[str] = frozenset(
    {
        # Private keys & certificates
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
        ".keystore",
        ".ppk",
        ".crt",
        ".cer",
        ".der",
        # Binary images, fonts, archives & executables
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tiff",
        ".svg",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".dat",
        ".class",
        ".jar",
        ".war",
        ".pyc",
        ".pyo",
        ".pyd",
        ".o",
        ".a",
        ".lib",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
        ".mkv",
        ".wasm",
        # Generated source maps
        ".map",
    }
)

EXCLUDED_MULTI_SUFFIXES: tuple[str, ...] = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".chunk.js",
)

# Secret redaction patterns applied to source files before AI consumption
_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.MULTILINE,
)
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:AIza[0-9A-Za-z\-_]{20,}|ghp_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,}|sk-[0-9A-Za-z\-_]{20,}|AKIA[0-9A-Z]{16})\b"
)
_CREDENTIAL_ASSIGN_RE = re.compile(
    r"(?i)(\b(?:api_?key|secret_?key|client_?secret|access_?token|auth_?token|private_?key|db_?password|password)\b\s*[:=]\s*)(['\"`])[^'\"`\r\n]{8,}\2"
)


@dataclass(frozen=True)
class ScanLimits:
    """Configurable repository scanning and AI context limits."""

    max_scanned_files: int = 500
    max_file_size_bytes: int = 100 * 1024
    max_ai_files: int = 50
    max_ai_context_chars: int = 60_000


def is_excluded_directory(dir_name: str) -> bool:
    """Return True when a directory should be skipped during scanning."""
    return dir_name in EXCLUDED_DIRECTORIES or dir_name.lower() in EXCLUDED_DIRECTORIES


def is_excluded_file(file_path: Path, max_file_size_bytes: int) -> tuple[bool, str | None]:
    """Check whether a file should be excluded for security, noise, or size reasons."""
    name_lower = file_path.name.lower()

    if name_lower == ".env" or name_lower.startswith(".env."):
        return True, "env_file"

    if name_lower in EXCLUDED_FILENAMES:
        return True, "excluded_filename"

    if name_lower.startswith("service-account") and name_lower.endswith(".json"):
        return True, "credential_file"

    if any(name_lower.endswith(suffix) for suffix in EXCLUDED_MULTI_SUFFIXES):
        return True, "generated_file"

    if file_path.suffix.lower() in EXCLUDED_EXTENSIONS:
        return True, "binary_or_key_extension"

    try:
        if file_path.is_symlink():
            return True, "symlink"
        if file_path.stat().st_size > max_file_size_bytes:
            return True, "exceeds_max_file_size"
    except OSError:
        return True, "unreadable_stat"

    return False, None


def sanitize_source_content(content: str) -> str:
    """Redact potential hardcoded secrets or private keys from source content."""
    sanitized = _PEM_BLOCK_RE.sub("[REDACTED_PRIVATE_KEY]", content)
    sanitized = _KNOWN_TOKEN_RE.sub("[REDACTED_TOKEN]", sanitized)
    sanitized = _CREDENTIAL_ASSIGN_RE.sub(r'\1"[REDACTED_SECRET]"', sanitized)
    return sanitized


def read_safe_text_file(file_path: Path, max_file_size_bytes: int) -> str | None:
    """Safely read a bounded UTF-8 text file and sanitize any accidental secrets.

    Returns None if the file appears binary, exceeds limits, or cannot be read.
    """
    excluded, _ = is_excluded_file(file_path, max_file_size_bytes)
    if excluded:
        return None

    try:
        raw_bytes = file_path.read_bytes()
    except OSError:
        return None

    if len(raw_bytes) > max_file_size_bytes:
        return None

    # Reject binary files containing null bytes
    if b"\x00" in raw_bytes[:4096]:
        return None

    text = raw_bytes.decode("utf-8", errors="replace")
    return sanitize_source_content(text)
