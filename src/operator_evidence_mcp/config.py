"""Configuration helpers for operator-evidence-mcp."""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVIDENCE_ROOT = PACKAGE_ROOT / "examples" / "evidence-root"
DEFAULT_BENCH_EVIDENCE_ROOT = PACKAGE_ROOT / "examples" / "bench-evidence-root"


def get_evidence_root() -> Path:
    """Return the configured evidence root as a resolved path."""
    configured = os.environ.get("OPERATOR_EVIDENCE_ROOT")
    root = Path(configured).expanduser() if configured else DEFAULT_EVIDENCE_ROOT
    return root.resolve()


def get_bench_evidence_root() -> Path:
    """Return the configured Hermes benchmark evidence root as a resolved path.

    Configured via OPERATOR_EVIDENCE_BENCH_ROOT.  The default is an explicit,
    repo-local fixture directory (never a live Jarvis path), matching this
    project's convention of a safe, self-contained default evidence root.
    Point OPERATOR_EVIDENCE_BENCH_ROOT at a read-only copy of the epoch
    evidence tree (for example, an exported StarkGrid epoch folder) to inspect real
    benchmark evidence.  This reader never writes, and never resolves paths
    outside the configured root.
    """
    configured = os.environ.get("OPERATOR_EVIDENCE_BENCH_ROOT")
    root = Path(configured).expanduser() if configured else DEFAULT_BENCH_EVIDENCE_ROOT
    return root.resolve()
