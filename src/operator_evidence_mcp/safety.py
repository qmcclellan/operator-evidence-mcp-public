"""Safety checks for public, read-only fixture access."""

from __future__ import annotations

import re
from pathlib import Path

SAFE_SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
MAX_LIMIT = 25
DEFAULT_LIMIT = 5
MAX_TEXT_LENGTH = 500

# SRE incident evidence reader constants.
MAX_INCIDENT_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
SUPPORTED_INCIDENT_SCHEMA_VERSIONS: frozenset[str] = frozenset({"1.0"})
APPROVED_INCIDENT_FILENAME = "incident-evidence.json"

# Hermes benchmark evidence reader constants.
MAX_BENCH_FILE_BYTES = 5 * 1024 * 1024  # 5 MB — cap per JSON evidence file read
DEFAULT_BENCH_LIST_LIMIT = 10  # default number of runs listed
MAX_BENCH_LIST_LIMIT = 50  # max number of runs listed
DEFAULT_STAGE_LIMIT = 10  # default stage-latency rows returned
MAX_STAGE_LIMIT = 25  # max stage-latency rows returned
HERMES_RUN_PREFIX = "hermes-baseline-"  # run directory name prefix
BENCH_SUBDIR = "bench"  # <bench_root>/<epoch_id>/bench/<run>/
# Filenames this reader is allowed to open inside a run directory.  Any other
# file in the run directory is never read.
APPROVED_BENCH_RESULT_FILENAME = "result.json"
APPROVED_BENCH_METRICS_FILENAME = "hermes-stage-metrics-summary.json"


def structured_error(code: str, message: str) -> dict[str, str]:
    """Return a safe structured error without leaking local paths."""
    return {"error": {"code": code, "message": message}}


def validate_slug(value: str, field_name: str) -> str:
    """Validate a source or run identifier as a small safe slug."""
    if not isinstance(value, str) or not SAFE_SLUG_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a safe slug")
    if Path(value).is_absolute() or ".." in Path(value).parts:
        raise ValueError(f"{field_name} must not be a path")
    return value


def reject_user_path(value: str, field_name: str) -> None:
    """Reject absolute paths and traversal in user-controlled text."""
    if Path(value).is_absolute() or ".." in Path(value).parts:
        raise ValueError(f"{field_name} must not be a path")


def clamp_limit(limit: int | None, *, default: int = DEFAULT_LIMIT, maximum: int = MAX_LIMIT) -> int:
    """Clamp a caller-supplied limit into a small safe range."""
    if limit is None:
        return default
    try:
        parsed = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(parsed, maximum))


def truncate_text(value: object, *, maximum: int = MAX_TEXT_LENGTH) -> object:
    """Truncate long public snippets or messages."""
    if not isinstance(value, str) or len(value) <= maximum:
        return value
    return f"{value[: maximum - 1]}…"


def safe_join(root: Path, *parts: str) -> Path:
    """Join path parts and ensure the resolved result stays under root."""
    resolved_root = root.resolve()
    candidate = resolved_root.joinpath(*parts).resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise ValueError("requested path escapes evidence root")
    return candidate
