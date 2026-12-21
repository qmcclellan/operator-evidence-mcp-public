"""MCP server exposing read-only operator evidence fixtures."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from . import __version__
from .hermes_bench_store import HermesBenchStore
from .incident_store import IncidentStore
from .store import EvidenceStore

mcp = FastMCP("operator-evidence-mcp")
mcp._mcp_server.version = __version__


def _store() -> EvidenceStore:
    return EvidenceStore()


def _incident_store() -> IncidentStore:
    return IncidentStore()


def _hermes_bench_store() -> HermesBenchStore:
    return HermesBenchStore()


@mcp.tool()
def list_sources() -> dict[str, Any]:
    """List available fixture evidence sources."""
    return _store().list_sources()


@mcp.tool()
def search_evidence(query: str, limit: int | None = None) -> dict[str, Any]:
    """Search fixture summaries and run manifests by title, tags, or snippet."""
    return _store().search_evidence(query, limit)


@mcp.tool()
def get_latest_summary(source: str) -> dict[str, Any]:
    """Return the latest summary for a source."""
    return _store().get_latest_summary(source)


@mcp.tool()
def list_runs(source: str) -> dict[str, Any]:
    """List run manifests available for a source."""
    return _store().list_runs(source)


@mcp.tool()
def get_run_manifest(source: str, run_id: str) -> dict[str, Any]:
    """Return a specific run manifest for a source."""
    return _store().get_run_manifest(source, run_id)


@mcp.tool()
def get_trace_samples(source: str, limit: int | None = None) -> dict[str, Any]:
    """Return a clamped set of trace samples for a source."""
    return _store().get_trace_samples(source, limit)


# ---------------------------------------------------------------------------
# SRE incident evidence reader — schema version 1.0
# ---------------------------------------------------------------------------


@mcp.tool()
def list_incident_runs(source: str) -> dict[str, Any]:
    """List runs that have an SRE incident-evidence artifact for a source.

    Returns "latest" first (if present), then named run IDs sorted alphabetically.
    Bounded to 25 entries. run_id values are safe slugs or the literal "latest".
    """
    return _incident_store().list_incident_runs(source)


@mcp.tool()
def get_incident_summary(source: str, run_id: str) -> dict[str, Any]:
    """Return metadata and a bounded incident list from an SRE incident-evidence artifact.

    Includes schema version, run metadata, benchmarkWindow, recordCounts, metrics,
    inputMutation (when present), total incident count, and up to 25 incident summaries.
    evidenceReferences are omitted from the list; use get_incident() for full detail.
    run_id may be "latest" or a named run slug.
    """
    return _incident_store().get_incident_summary(source, run_id)


@mcp.tool()
def get_incident(source: str, run_id: str, index: int) -> dict[str, Any]:
    """Return one incident from an SRE incident-evidence artifact by zero-based index.

    Incidents are in the deterministic order produced by SRE Log Pipeline.
    Index 0 is the first incident. evidenceReferences are included (capped at 5)
    but are metadata only — they do not authorize reading arbitrary source files.
    run_id may be "latest" or a named run slug.
    """
    return _incident_store().get_incident(source, run_id, index)


# ---------------------------------------------------------------------------
# Hermes benchmark evidence reader (StarkGrid epoch bench evidence)
# ---------------------------------------------------------------------------


@mcp.tool()
def list_hermes_benchmark_runs(epoch_id: str, limit: int | None = None) -> dict[str, Any]:
    """List Hermes benchmark evidence runs for an epoch, newest first.

    Runs are discovered under <bench_root>/<epoch_id>/bench/hermes-baseline-*/.
    Read-only: this tool never runs a benchmark or connects to Kafka/Docker.
    Bounded to `limit` runs (default 10, max 50). Each entry reports the run id,
    the evidence path relative to the bench root, a parsed timestamp, which
    evidence files are present, and headline result fields when result.json exists.
    """
    return _hermes_bench_store().list_hermes_benchmark_runs(epoch_id, limit)


@mcp.tool()
def get_latest_hermes_benchmark(epoch_id: str) -> dict[str, Any]:
    """Return the newest Hermes benchmark summary for an epoch.

    Read-only. Chooses the run with the greatest directory-name timestamp and
    returns headline result fields (produced, deltas, hermesDlqDelta,
    metricsHarvested, drained), which evidence files are present, a
    success/failure classification, top stages by p95, and a concise
    interpretation. Warns when Hermes DLQ has a pre-existing absolute backlog
    while the benchmark delta is zero, and when metrics are missing/not harvested.
    """
    return _hermes_bench_store().get_latest_hermes_benchmark(epoch_id)


@mcp.tool()
def get_hermes_benchmark_summary(epoch_id: str, run_id: str) -> dict[str, Any]:
    """Return the Hermes benchmark summary for one explicitly named run.

    Read-only. Same shape as get_latest_hermes_benchmark, for the given run_id
    (a hermes-baseline-* directory name) under the epoch's bench directory.
    """
    return _hermes_bench_store().get_hermes_benchmark_summary(epoch_id, run_id)


@mcp.tool()
def get_hermes_stage_latency(
    epoch_id: str,
    run_id: str,
    sort_by: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Return a bounded, sorted Hermes stage-latency table for one run.

    Read-only. Reads hermes-stage-metrics-summary.json only. `sort_by` is one of
    avg|p95|p99|max (default p95); stages are sorted descending. Bounded to
    `limit` rows (default 10, max 25). Surfaces a status/warnings when metrics
    are missing or were not harvested rather than raising.
    """
    return _hermes_bench_store().get_hermes_stage_latency(epoch_id, run_id, sort_by, limit)
