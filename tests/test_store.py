from __future__ import annotations

import pytest

from operator_evidence_mcp.__main__ import main
from operator_evidence_mcp.safety import MAX_LIMIT
from operator_evidence_mcp.server import mcp
from operator_evidence_mcp.store import EvidenceStore


def test_tools_return_expected_fixture_data() -> None:
    store = EvidenceStore()

    sources = store.list_sources()
    assert sources["sources"][0]["id"] == "demo-ops"

    summary = store.get_latest_summary("demo-ops")
    assert summary["summary"]["title"] == "Daily fixture health summary"

    runs = store.list_runs("demo-ops")
    assert {run["run_id"] for run in runs["runs"]} == {"run-2026-01-15", "run-2026-01-16"}

    manifest = store.get_run_manifest("demo-ops", "run-2026-01-16")
    assert manifest["manifest"]["status"] == "complete"

    traces = store.get_trace_samples("demo-ops", 2)
    assert len(traces["traces"]) == 2
    assert traces["traces"][0]["trace_id"] == "trace-demo-001"


def test_search_works_against_fixture_snippets_tags_and_title() -> None:
    store = EvidenceStore()

    title_result = store.search_evidence("Latency fixture", 5)
    assert any(result["run_id"] == "run-2026-01-16" for result in title_result["results"])

    tag_result = store.search_evidence("baseline", 5)
    assert tag_result["results"][0]["run_id"] == "run-2026-01-15"

    snippet_result = store.search_evidence("Queue latency", 5)
    assert any(result["kind"] == "summary" for result in snippet_result["results"])


def test_path_traversal_is_blocked() -> None:
    store = EvidenceStore()

    assert store.get_latest_summary("../demo-ops")["error"]["code"] == "invalid_source"
    assert store.get_run_manifest("demo-ops", "../run")["error"]["code"] == "invalid_identifier"
    assert store.search_evidence("../secret", 5)["error"]["code"] == "invalid_query"


def test_missing_source_is_handled_safely() -> None:
    response = EvidenceStore().get_latest_summary("missing-source")

    assert response == {"error": {"code": "source_not_found", "message": "source was not found"}}


def test_limit_handling_is_clamped() -> None:
    store = EvidenceStore()

    assert store.get_trace_samples("demo-ops", 999)["limit"] == MAX_LIMIT
    assert len(store.get_trace_samples("demo-ops", 0)["traces"]) == 1
    assert store.search_evidence("fixture", 999)["limit"] == MAX_LIMIT


def test_no_write_or_mutation_tools_exist() -> None:
    tool_names = set(mcp._tool_manager._tools)

    # v0.1.x: 6 original fixture tools.
    # v0.2.x: +3 SRE incident evidence reader tools (schema 1.0) — subtotal 9.
    # v0.3.x: +4 Hermes benchmark evidence reader tools — total 13.
    #
    # The previous "exactly nine tools" invariant was intentionally superseded by
    # an explicit operator-approved contract change (see docs/tool-contract.md and
    # docs/security-boundary.md).  The read-only / no-mutation boundary is
    # unchanged: all thirteen tools are read-only evidence readers.
    allowed_tool_names = {
        "list_sources",
        "search_evidence",
        "get_latest_summary",
        "list_runs",
        "get_run_manifest",
        "get_trace_samples",
        # SRE incident evidence reader (schema 1.0)
        "list_incident_runs",
        "get_incident_summary",
        "get_incident",
        # Hermes benchmark evidence reader (StarkGrid epoch bench evidence)
        "list_hermes_benchmark_runs",
        "get_latest_hermes_benchmark",
        "get_hermes_benchmark_summary",
        "get_hermes_stage_latency",
    }
    assert tool_names == allowed_tool_names
    assert len(tool_names) == 13

    forbidden_terms = (
        "write",
        "create",
        "update",
        "delete",
        "remove",
        "mutate",
        "replay",
        "retry",
        "trigger",
        "execute",
        "exec",
        "shell",
        "ssh",
        "docker",
        "ingest",
        "pipeline",
        "n8n",
    )
    assert not any(term in tool_name for tool_name in tool_names for term in forbidden_terms)


def test_cli_entrypoint_exposes_safe_version_smoke(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])

    assert exc_info.value.code == 0
    assert "operator-evidence-mcp" in capsys.readouterr().out


def test_mcp_server_version_is_project_version() -> None:
    from operator_evidence_mcp import __version__
    from operator_evidence_mcp.server import mcp

    opts = mcp._mcp_server.create_initialization_options()
    assert opts.server_version == __version__
    assert opts.server_name == "operator-evidence-mcp"
