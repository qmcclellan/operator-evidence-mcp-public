"""Tests for the SRE incident evidence reader (IncidentStore).

All fixtures are sanitized static JSON files under tests/fixtures/sre-incident/.
No live SRE Log Pipeline, Docker, Kafka, StarkGrid, or network access.
"""

from __future__ import annotations

import json
from pathlib import Path

from operator_evidence_mcp.incident_store import IncidentStore
from operator_evidence_mcp.safety import (
    APPROVED_INCIDENT_FILENAME,
    MAX_INCIDENT_FILE_BYTES,
    MAX_LIMIT,
    SUPPORTED_INCIDENT_SCHEMA_VERSIONS,
)

FIXTURES_ROOT = Path(__file__).parent / "fixtures" / "sre-incident"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_store(root: Path) -> IncidentStore:
    return IncidentStore(root)


def write_incident(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def minimal_artifact(**overrides) -> dict:
    base: dict = {
        "schemaVersion": "1.0",
        "incidents": [],
        "metrics": {"finalKafkaLag": None, "manifestCollisionCount": None},
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Valid evidence — schema 1.0
# ---------------------------------------------------------------------------


def test_schema_version_10_accepted() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert "error" not in result
    assert result["schema_version"] == "1.0"


def test_artifact_incident_count_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["incident_count"] == 2


def test_incidents_listed_deterministically() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    services = [inc["service"] for inc in result["incidents"]]
    assert services == ["alpha-service", "beta-service"]


def test_zero_final_kafka_lag_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["metrics"]["finalKafkaLag"] == 0


def test_nonzero_manifest_collision_count_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["metrics"]["manifestCollisionCount"] == 2


def test_false_mutation_detected_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["inputMutation"]["detected"] is False


def test_zero_changed_input_count_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["inputMutation"]["changedInputCount"] == 0


def test_benchmark_window_exposed() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["benchmarkWindow"]["start"] == "2026-01-01T11:00:00Z"
    assert result["benchmarkWindow"]["end"] == "2026-01-01T12:00:00Z"
    assert result["benchmarkWindow"]["boundary"] == "inclusive"


def test_record_counts_exposed() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    rc = result["recordCounts"]
    assert rc["included"] == 4
    assert rc["excluded"] == 1
    assert rc["missingTimestamp"] == 0
    assert rc["invalidTimestamp"] == 0


def test_run_id_and_dig_plate_id_exposed() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")
    assert result["runId"] == "20260101T120000Z"
    assert result["digPlateId"] == "fixture-plate-001"


def test_one_incident_retrieved_correctly() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 0)
    assert "error" not in result
    inc = result["incident"]
    assert inc["service"] == "alpha-service"
    assert inc["stage"] == "parse"
    assert inc["failureCode"] == "PARSE_ERROR"
    assert inc["failureAction"] == "skip"
    assert inc["traceId"] == "trace-alpha-001"
    assert inc["occurrences"] == 3
    assert inc["firstTimestamp"] == "2026-01-01T11:01:00Z"
    assert inc["lastTimestamp"] == "2026-01-01T11:30:00Z"
    assert result["incident_count"] == 2
    assert result["index"] == 0


def test_bounded_evidence_references_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 0)
    refs = result["incident"]["evidenceReferences"]
    assert len(refs) == 2
    assert refs[0]["sourceFile"] == "alpha.jsonl"
    assert refs[0]["sourceLine"] == 5
    assert refs[1]["sourceLine"] == 12


def test_empty_evidence_references_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 1)
    assert result["incident"]["evidenceReferences"] == []


def test_null_failure_action_preserved() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 1)
    assert result["incident"]["failureAction"] is None


def test_named_run_returns_same_content() -> None:
    store = make_store(FIXTURES_ROOT)
    latest = store.get_incident_summary("test-source", "latest")
    named = store.get_incident_summary("test-source", "run-alpha")
    assert latest["incident_count"] == named["incident_count"]
    assert latest["incidents"] == named["incidents"]
    assert latest["metrics"] == named["metrics"]
    assert latest["inputMutation"] == named["inputMutation"]


# ---------------------------------------------------------------------------
# Run discovery
# ---------------------------------------------------------------------------


def test_list_incident_runs_returns_latest_and_named() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.list_incident_runs("test-source")
    assert "error" not in result
    run_ids = [r["run_id"] for r in result["runs"]]
    assert run_ids[0] == "latest"
    assert "run-alpha" in run_ids


def test_list_incident_runs_latest_first() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.list_incident_runs("test-source")
    assert result["runs"][0]["run_id"] == "latest"


def test_list_incident_runs_named_runs_sorted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for run_id in ("run-charlie", "run-alpha", "run-bravo"):
        write_incident(
            root / "my-source" / "runs" / run_id / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("my-source")
    run_ids = [r["run_id"] for r in result["runs"]]
    assert run_ids == ["run-alpha", "run-bravo", "run-charlie"]


def test_list_incident_runs_bounded(tmp_path: Path) -> None:
    root = tmp_path / "root"
    # Create MAX_LIMIT + 5 run directories with incident files.
    for i in range(MAX_LIMIT + 5):
        write_incident(
            root / "big-source" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("big-source")
    assert len(result["runs"]) <= MAX_LIMIT


def test_list_incident_runs_no_runs_returns_empty(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "empty-source").mkdir(parents=True)
    store = make_store(root)
    result = store.list_incident_runs("empty-source")
    assert result == {"source": "empty-source", "runs": []}


def test_list_incident_runs_missing_source() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.list_incident_runs("no-such-source")
    assert result["error"]["code"] == "source_not_found"


# ---------------------------------------------------------------------------
# Missing and malformed evidence
# ---------------------------------------------------------------------------


def test_missing_incident_file_returns_run_not_found(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "src1" / "runs" / "run-x").mkdir(parents=True)
    store = make_store(root)
    result = store.get_incident_summary("src1", "run-x")
    assert result["error"]["code"] == "run_not_found"


def test_malformed_json_returns_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    path = root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME
    path.parent.mkdir(parents=True)
    path.write_text("{not valid json", encoding="utf-8")
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "malformed_json"


def test_wrong_top_level_type_returns_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    path = root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME
    path.parent.mkdir(parents=True)
    path.write_text("[1, 2, 3]", encoding="utf-8")
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "invalid_schema"


def test_missing_schema_version_returns_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"incidents": [], "metrics": {}}
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "invalid_schema"


def test_unsupported_schema_version_returns_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"schemaVersion": "99.0", "incidents": [], "metrics": {}}
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "unsupported_schema_version"


def test_incidents_not_a_list_returns_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"schemaVersion": "1.0", "incidents": "should-be-list", "metrics": {}}
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "invalid_schema"


def test_incident_entry_not_an_object_returns_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"schemaVersion": "1.0", "incidents": ["not-a-dict"], "metrics": {}}
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "invalid_schema"


def test_oversized_artifact_returns_file_too_large(tmp_path: Path) -> None:
    root = tmp_path / "root"
    path = root / "big-src" / "latest" / APPROVED_INCIDENT_FILENAME
    path.parent.mkdir(parents=True)
    # Write a file larger than MAX_INCIDENT_FILE_BYTES.
    path.write_bytes(b"x" * (MAX_INCIDENT_FILE_BYTES + 1))
    store = make_store(root)
    result = store.get_incident_summary("big-src", "latest")
    assert result["error"]["code"] == "file_too_large"


def test_excessive_incident_count_truncated(tmp_path: Path) -> None:
    root = tmp_path / "root"
    incidents = [
        {
            "service": f"svc-{i}",
            "stage": "parse",
            "failureCode": "ERR",
            "failureAction": "skip",
            "traceId": None,
            "sourcePath": None,
            "sourceType": None,
            "occurrences": 1,
            "firstTimestamp": None,
            "lastTimestamp": None,
            "evidenceReferences": [],
        }
        for i in range(MAX_LIMIT + 10)
    ]
    data = minimal_artifact(incidents=incidents)
    write_incident(root / "big-src" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("big-src", "latest")
    assert "error" not in result
    assert result["incident_count"] == MAX_LIMIT + 10
    assert len(result["incidents"]) == MAX_LIMIT
    assert result.get("incidents_truncated") is True


# ---------------------------------------------------------------------------
# Filesystem safety
# ---------------------------------------------------------------------------


def test_traversal_in_source_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("../test-source", "latest")
    assert result["error"]["code"] == "invalid_source"


def test_traversal_in_run_id_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "../run")
    assert result["error"]["code"] == "invalid_identifier"


def test_absolute_path_in_source_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("/etc/passwd", "latest")
    assert result["error"]["code"] == "invalid_source"


def test_absolute_path_in_run_id_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "/etc/passwd")
    assert result["error"]["code"] == "invalid_identifier"


def test_symlink_escape_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    outside.mkdir()
    target_file = outside / APPROVED_INCIDENT_FILENAME
    target_file.write_text(
        json.dumps(minimal_artifact()),
        encoding="utf-8",
    )

    source_latest = root / "sym-source" / "latest"
    source_latest.mkdir(parents=True)
    symlink = source_latest / APPROVED_INCIDENT_FILENAME
    symlink.symlink_to(target_file)

    store = make_store(root)
    result = store.get_incident_summary("sym-source", "latest")
    assert "error" in result


def test_unapproved_filename_not_readable(tmp_path: Path) -> None:
    # Place only an unapproved file; incident-evidence.json is absent.
    root = tmp_path / "root"
    path = root / "src1" / "latest" / "other-file.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(minimal_artifact()), encoding="utf-8")
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    # Only incident-evidence.json is approved; other-file.json must not be read.
    assert result["error"]["code"] == "run_not_found"


def test_configured_root_confinement(tmp_path: Path) -> None:
    root_a = tmp_path / "root-a"
    root_b = tmp_path / "root-b"
    write_incident(
        root_b / "secret-source" / "latest" / APPROVED_INCIDENT_FILENAME,
        minimal_artifact(),
    )
    store = make_store(root_a)
    result = store.get_incident_summary("secret-source", "latest")
    assert result["error"]["code"] == "source_not_found"


def test_absolute_host_paths_not_in_responses(tmp_path: Path) -> None:
    root = tmp_path / "root"
    write_incident(
        root / "my-source" / "latest" / APPROVED_INCIDENT_FILENAME,
        minimal_artifact(),
    )
    store = make_store(root)

    summary = store.get_incident_summary("my-source", "latest")
    assert str(tmp_path) not in json.dumps(summary)

    runs = store.list_incident_runs("my-source")
    assert str(tmp_path) not in json.dumps(runs)

    missing = store.get_incident_summary("my-source", "no-such-run")
    assert str(tmp_path) not in json.dumps(missing)


# ---------------------------------------------------------------------------
# Bounds
# ---------------------------------------------------------------------------


def test_result_count_cap_enforced(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for i in range(MAX_LIMIT + 5):
        write_incident(
            root / "src1" / "runs" / f"r{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")
    assert len(result["runs"]) <= MAX_LIMIT


def test_incident_list_bounded_in_summary(tmp_path: Path) -> None:
    root = tmp_path / "root"
    incidents = [
        {
            "service": "svc",
            "stage": "s",
            "failureCode": "E",
            "failureAction": None,
            "traceId": None,
            "sourcePath": None,
            "sourceType": None,
            "occurrences": 1,
            "firstTimestamp": None,
            "lastTimestamp": None,
            "evidenceReferences": [],
        }
        for _ in range(MAX_LIMIT + 1)
    ]
    write_incident(
        root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME,
        minimal_artifact(incidents=incidents),
    )
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert len(result["incidents"]) == MAX_LIMIT
    assert result["incident_count"] == MAX_LIMIT + 1


def test_evidence_references_capped(tmp_path: Path) -> None:
    root = tmp_path / "root"
    incidents = [
        {
            "service": "svc",
            "stage": "s",
            "failureCode": "E",
            "failureAction": None,
            "traceId": None,
            "sourcePath": None,
            "sourceType": None,
            "occurrences": 1,
            "firstTimestamp": None,
            "lastTimestamp": None,
            "evidenceReferences": [{"sourceFile": f"f{i}.jsonl", "sourceLine": i} for i in range(10)],
        }
    ]
    write_incident(
        root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME,
        minimal_artifact(incidents=incidents),
    )
    store = make_store(root)
    result = store.get_incident("src1", "latest", 0)
    assert len(result["incident"]["evidenceReferences"]) <= 5


def test_no_normalized_jsonl_exposed(tmp_path: Path) -> None:
    # Even if normalized.jsonl exists alongside incident-evidence.json, it must not be read.
    root = tmp_path / "root"
    latest = root / "src1" / "latest"
    latest.mkdir(parents=True)
    write_incident(latest / APPROVED_INCIDENT_FILENAME, minimal_artifact())
    (latest / "normalized.jsonl").write_text('{"level": "info"}\n', encoding="utf-8")
    store = make_store(root)
    # Smoke check: incident tools work without touching normalized.jsonl.
    result = store.get_incident_summary("src1", "latest")
    assert "error" not in result
    # Verify no normalized.jsonl content appears in the response.
    assert "normalized" not in json.dumps(result)


# ---------------------------------------------------------------------------
# Incident index selection
# ---------------------------------------------------------------------------


def test_get_incident_by_index() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 1)
    assert "error" not in result
    assert result["incident"]["service"] == "beta-service"
    assert result["index"] == 1


def test_get_incident_negative_index_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", -1)
    assert result["error"]["code"] == "invalid_index"


def test_get_incident_out_of_range_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 999)
    assert result["error"]["code"] == "invalid_index"


def test_get_incident_float_index_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", 1.0)  # type: ignore[arg-type]
    assert result["error"]["code"] == "invalid_identifier"


def test_get_incident_string_index_rejected() -> None:
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", "0")  # type: ignore[arg-type]
    assert result["error"]["code"] == "invalid_identifier"


def test_get_incident_bool_index_rejected() -> None:
    # bool is a subclass of int; must be rejected.
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident("test-source", "latest", True)  # type: ignore[arg-type]
    assert result["error"]["code"] == "invalid_identifier"


# ---------------------------------------------------------------------------
# Optional sections absent
# ---------------------------------------------------------------------------


def test_optional_sections_absent_no_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"schemaVersion": "1.0", "incidents": [], "metrics": {"finalKafkaLag": None, "manifestCollisionCount": None}}
    write_incident(root / "bare-source" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("bare-source", "latest")
    assert "error" not in result
    assert "inputMutation" not in result
    assert "benchmarkWindow" not in result
    assert "recordCounts" not in result


def test_metrics_non_object_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"schemaVersion": "1.0", "incidents": [], "metrics": "bad"}
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "invalid_schema"


def test_input_mutation_non_object_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = {"schemaVersion": "1.0", "incidents": [], "metrics": {}, "inputMutation": 42}
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")
    assert result["error"]["code"] == "invalid_schema"


# ---------------------------------------------------------------------------
# Contract regression — existing tools and behavior unchanged
# ---------------------------------------------------------------------------


def test_existing_mcp_tools_remain_available() -> None:
    from operator_evidence_mcp.server import mcp

    tool_names = set(mcp._tool_manager._tools)
    original_tools = {
        "list_sources",
        "search_evidence",
        "get_latest_summary",
        "list_runs",
        "get_run_manifest",
        "get_trace_samples",
    }
    assert original_tools.issubset(tool_names)


def test_existing_fixture_behavior_unchanged() -> None:
    from operator_evidence_mcp.store import EvidenceStore

    store = EvidenceStore()
    sources = store.list_sources()
    assert sources["sources"][0]["id"] == "demo-ops"

    summary = store.get_latest_summary("demo-ops")
    assert summary["summary"]["title"] == "Daily fixture health summary"


def test_incident_tools_do_not_appear_in_forbidden_terms() -> None:
    incident_tool_names = {"list_incident_runs", "get_incident_summary", "get_incident"}
    forbidden_terms = (
        "write", "create", "update", "delete", "remove", "mutate",
        "replay", "retry", "trigger", "execute", "exec", "shell",
        "ssh", "docker", "ingest", "pipeline", "n8n",
    )
    for name in incident_tool_names:
        assert not any(term in name for term in forbidden_terms)


def test_supported_schema_versions_constant() -> None:
    assert "1.0" in SUPPORTED_INCIDENT_SCHEMA_VERSIONS


def test_approved_filename_constant() -> None:
    assert APPROVED_INCIDENT_FILENAME == "incident-evidence.json"


# ---------------------------------------------------------------------------
# Hardening: Fix 1 — run-ID slug validation in discovery
# ---------------------------------------------------------------------------


def test_invalid_run_dir_names_are_skipped(tmp_path: Path) -> None:
    root = tmp_path / "root"
    # Directories with names that fail validate_slug must be silently skipped.
    for bad_name in ("bad run", ".hidden", "run.with.dots"):
        path = root / "src1" / "runs" / bad_name / APPROVED_INCIDENT_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(minimal_artifact()), encoding="utf-8")
    # One valid run alongside the invalid ones.
    write_incident(root / "src1" / "runs" / "run-alpha" / APPROVED_INCIDENT_FILENAME, minimal_artifact())

    store = make_store(root)
    result = store.list_incident_runs("src1")
    run_ids = [r["run_id"] for r in result["runs"]]

    assert "run-alpha" in run_ids
    assert "bad run" not in run_ids
    assert ".hidden" not in run_ids
    assert "run.with.dots" not in run_ids


def test_only_slug_valid_run_ids_returned(tmp_path: Path) -> None:
    root = tmp_path / "root"
    # Mix of invalid and valid names.
    invalid = ("bad run", ".hidden", "run.with.dots")
    valid = ("run-alpha", "run-beta")
    for name in invalid:
        path = root / "src1" / "runs" / name / APPROVED_INCIDENT_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(minimal_artifact()), encoding="utf-8")
    for name in valid:
        write_incident(root / "src1" / "runs" / name / APPROVED_INCIDENT_FILENAME, minimal_artifact())

    store = make_store(root)
    result = store.list_incident_runs("src1")
    run_ids = [r["run_id"] for r in result["runs"]]

    assert set(run_ids) == set(valid)


def test_discovered_run_ids_accepted_by_retrieval(tmp_path: Path) -> None:
    """Every run_id returned by list_incident_runs must be usable by get_incident_summary."""
    root = tmp_path / "root"
    for name in ("bad run", "run-alpha", ".hidden"):
        path = root / "src1" / "runs" / name / APPROVED_INCIDENT_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(minimal_artifact()), encoding="utf-8")

    store = make_store(root)
    discovery = store.list_incident_runs("src1")

    for entry in discovery["runs"]:
        rid = entry["run_id"]
        retrieval = store.get_incident_summary("src1", rid)
        assert "error" not in retrieval, f"run_id {rid!r} from discovery was rejected by retrieval"


def test_valid_run_id_ordering_preserved_after_filtering(tmp_path: Path) -> None:
    root = tmp_path / "root"
    # Insert an invalid name between two valid names.
    for name in ("run-charlie", "bad name", "run-alpha"):
        path = root / "src1" / "runs" / name / APPROVED_INCIDENT_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(minimal_artifact()), encoding="utf-8")

    store = make_store(root)
    result = store.list_incident_runs("src1")
    run_ids = [r["run_id"] for r in result["runs"]]

    # Invalid name dropped; remaining are in sorted order.
    assert run_ids == ["run-alpha", "run-charlie"]


# ---------------------------------------------------------------------------
# Hardening: Fix 2 — runs_truncated flag
# ---------------------------------------------------------------------------


def test_runs_truncated_flag_set_when_over_limit(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for i in range(MAX_LIMIT + 2):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert result.get("runs_truncated") is True


def test_runs_truncated_flag_absent_when_at_limit(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for i in range(MAX_LIMIT):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert "runs_truncated" not in result


def test_runs_truncated_flag_absent_when_under_limit(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for i in range(3):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == 3
    assert "runs_truncated" not in result


def test_latest_counts_toward_limit(tmp_path: Path) -> None:
    root = tmp_path / "root"
    # latest + MAX_LIMIT named runs → total MAX_LIMIT+1, so truncated.
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, minimal_artifact())
    for i in range(MAX_LIMIT):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert result["runs"][0]["run_id"] == "latest"
    assert result.get("runs_truncated") is True


def test_latest_does_not_trigger_truncation_alone(tmp_path: Path) -> None:
    root = tmp_path / "root"
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, minimal_artifact())
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == 1
    assert result["runs"][0]["run_id"] == "latest"
    assert "runs_truncated" not in result


def test_truncation_applies_to_sorted_prefix(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for i in range(MAX_LIMIT + 5):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    returned_ids = [r["run_id"] for r in result["runs"]]
    # Must be the alphabetically first MAX_LIMIT slugs.
    assert returned_ids == [f"run-{i:04d}" for i in range(MAX_LIMIT)]
    assert result.get("runs_truncated") is True


# ---------------------------------------------------------------------------
# Hardening: Fix 3 — metadata field whitelist
# ---------------------------------------------------------------------------


def test_unknown_benchmark_window_fields_omitted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        benchmarkWindow={
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-01T01:00:00Z",
            "boundary": "inclusive",
            "unknownField": "secret-value",
            "nestedUnknown": {"deep": "data"},
        }
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    bw = result["benchmarkWindow"]
    assert "unknownField" not in bw
    assert "nestedUnknown" not in bw
    assert bw["start"] == "2026-01-01T00:00:00Z"
    assert bw["end"] == "2026-01-01T01:00:00Z"
    assert bw["boundary"] == "inclusive"


def test_unknown_metrics_fields_omitted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        metrics={
            "finalKafkaLag": 42,
            "manifestCollisionCount": 1,
            "secretMetric": [1, 2, 3],
            "internalState": {"hidden": True},
        }
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    m = result["metrics"]
    assert "secretMetric" not in m
    assert "internalState" not in m
    assert m["finalKafkaLag"] == 42
    assert m["manifestCollisionCount"] == 1


def test_unknown_input_mutation_fields_omitted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        inputMutation={
            "detected": False,
            "changedInputCount": 0,
            "causation": "claimed-root-cause",
            "extraProof": {"files": ["a", "b"]},
        }
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    im = result["inputMutation"]
    assert "causation" not in im
    assert "extraProof" not in im
    assert im["detected"] is False
    assert im["changedInputCount"] == 0


def test_unknown_record_counts_fields_omitted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        recordCounts={
            "included": 10,
            "excluded": 2,
            "missingTimestamp": 0,
            "invalidTimestamp": 0,
            "extraCounter": 999,
            "internalArray": [1, 2, 3],
        }
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    rc = result["recordCounts"]
    assert "extraCounter" not in rc
    assert "internalArray" not in rc
    assert rc["included"] == 10
    assert rc["excluded"] == 2


def test_large_unknown_arrays_not_in_response(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        metrics={
            "finalKafkaLag": 0,
            "manifestCollisionCount": None,
            "bigUnknown": list(range(1000)),
        }
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    assert "bigUnknown" not in result["metrics"]
    # Size of the response is bounded even with a large unknown field in the artifact.
    assert len(json.dumps(result)) < 10_000


def test_large_unknown_dicts_not_in_response(tmp_path: Path) -> None:
    root = tmp_path / "root"
    large_dict = {f"k{i}": f"value-{i}" for i in range(500)}
    data = minimal_artifact(
        benchmarkWindow={
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-01T01:00:00Z",
            "boundary": "inclusive",
            "massiveUnknown": large_dict,
        }
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    bw = result["benchmarkWindow"]
    assert "massiveUnknown" not in bw
    assert len(json.dumps(result)) < 10_000


def test_zero_false_null_values_preserved_in_whitelisted_fields(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        metrics={"finalKafkaLag": 0, "manifestCollisionCount": None},
        inputMutation={"detected": False, "changedInputCount": 0},
        recordCounts={"included": 0, "excluded": 0, "missingTimestamp": 0, "invalidTimestamp": 0},
        benchmarkWindow={
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-01T01:00:00Z",
            "boundary": "inclusive",
        },
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    assert result["metrics"]["finalKafkaLag"] == 0
    assert result["metrics"]["manifestCollisionCount"] is None
    assert result["inputMutation"]["detected"] is False
    assert result["inputMutation"]["changedInputCount"] == 0
    assert result["recordCounts"]["included"] == 0
    assert result["recordCounts"]["missingTimestamp"] == 0


def test_metadata_output_is_deterministic(tmp_path: Path) -> None:
    root = tmp_path / "root"
    data = minimal_artifact(
        metrics={"finalKafkaLag": 5, "manifestCollisionCount": 3, "unknown": "x"},
        inputMutation={"detected": True, "changedInputCount": 2, "extra": "y"},
    )
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)

    r1 = store.get_incident_summary("src1", "latest")
    r2 = store.get_incident_summary("src1", "latest")
    assert r1 == r2


def test_whitelisted_fields_complete_for_schema_10() -> None:
    """Smoke-check that all schema 1.0 whitelisted fields are exposed."""
    store = make_store(FIXTURES_ROOT)
    result = store.get_incident_summary("test-source", "latest")

    # benchmarkWindow
    bw = result["benchmarkWindow"]
    assert "start" in bw and "end" in bw and "boundary" in bw

    # metrics
    m = result["metrics"]
    assert "finalKafkaLag" in m and "manifestCollisionCount" in m

    # inputMutation
    im = result["inputMutation"]
    assert "detected" in im and "changedInputCount" in im

    # recordCounts
    rc = result["recordCounts"]
    assert all(k in rc for k in ("included", "excluded", "missingTimestamp", "invalidTimestamp"))


# ---------------------------------------------------------------------------
# Fix 1 — _pick_fields presence rule: absent ≠ explicit null
# ---------------------------------------------------------------------------


def test_pick_fields_absent_key_omitted() -> None:
    result = IncidentStore._pick_fields(
        {"finalKafkaLag": 0},
        ("finalKafkaLag", "manifestCollisionCount"),
    )
    assert "finalKafkaLag" in result
    assert "manifestCollisionCount" not in result


def test_pick_fields_explicit_null_preserved() -> None:
    result = IncidentStore._pick_fields(
        {"finalKafkaLag": 0, "manifestCollisionCount": None},
        ("finalKafkaLag", "manifestCollisionCount"),
    )
    assert "manifestCollisionCount" in result
    assert result["manifestCollisionCount"] is None


def test_pick_fields_zero_preserved() -> None:
    result = IncidentStore._pick_fields(
        {"finalKafkaLag": 0, "manifestCollisionCount": None},
        ("finalKafkaLag", "manifestCollisionCount"),
    )
    assert result["finalKafkaLag"] == 0


def test_pick_fields_false_preserved() -> None:
    result = IncidentStore._pick_fields(
        {"detected": False, "changedInputCount": 0},
        ("detected", "changedInputCount", "extra"),
    )
    assert result["detected"] is False
    assert "extra" not in result


def test_pick_fields_unknown_key_in_raw_ignored() -> None:
    result = IncidentStore._pick_fields(
        {"finalKafkaLag": 1, "secret": "data"},
        ("finalKafkaLag", "manifestCollisionCount"),
    )
    assert "secret" not in result
    assert "manifestCollisionCount" not in result


def test_absent_metadata_field_not_invented_as_null(tmp_path: Path) -> None:
    """An absent whitelisted field must be omitted, not returned as null."""
    root = tmp_path / "root"
    # Only finalKafkaLag present; manifestCollisionCount absent from artifact.
    data = minimal_artifact(metrics={"finalKafkaLag": 7})
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, data)
    store = make_store(root)
    result = store.get_incident_summary("src1", "latest")

    assert result["metrics"]["finalKafkaLag"] == 7
    assert "manifestCollisionCount" not in result["metrics"]


# ---------------------------------------------------------------------------
# Fix 2 — Bounded run discovery: stop after remaining+1 valid entries
# ---------------------------------------------------------------------------


def test_invalid_dirs_do_not_count_toward_truncation(tmp_path: Path) -> None:
    """Invalid slug dirs alongside exactly MAX_LIMIT valid runs must not set truncated."""
    root = tmp_path / "root"
    for i in range(MAX_LIMIT):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    for bad in ("bad run", ".hidden", "run.with.dots"):
        path = root / "src1" / "runs" / bad / APPROVED_INCIDENT_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(minimal_artifact()), encoding="utf-8")

    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert "runs_truncated" not in result


def test_exactly_remaining_plus_one_valid_runs_sets_truncation(tmp_path: Path) -> None:
    """remaining+1 valid named runs is the minimum to trigger runs_truncated."""
    root = tmp_path / "root"
    # No latest, so remaining = MAX_LIMIT. Exactly MAX_LIMIT+1 valid named runs.
    for i in range(MAX_LIMIT + 1):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert result.get("runs_truncated") is True
    # Must be the alphabetically first MAX_LIMIT slugs.
    returned_ids = [r["run_id"] for r in result["runs"]]
    assert returned_ids == [f"run-{i:04d}" for i in range(MAX_LIMIT)]


def test_exactly_remaining_valid_runs_no_truncation(tmp_path: Path) -> None:
    """Exactly remaining valid named runs: all returned, no truncation flag."""
    root = tmp_path / "root"
    for i in range(MAX_LIMIT):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert "runs_truncated" not in result


def test_latest_reduces_named_run_capacity_for_bounded_scan(tmp_path: Path) -> None:
    """With latest present, capacity for named runs is MAX_LIMIT-1."""
    root = tmp_path / "root"
    write_incident(root / "src1" / "latest" / APPROVED_INCIDENT_FILENAME, minimal_artifact())
    # MAX_LIMIT named runs: fills the remaining MAX_LIMIT-1 slots plus one extra.
    for i in range(MAX_LIMIT):
        write_incident(
            root / "src1" / "runs" / f"run-{i:04d}" / APPROVED_INCIDENT_FILENAME,
            minimal_artifact(),
        )
    store = make_store(root)
    result = store.list_incident_runs("src1")

    assert len(result["runs"]) == MAX_LIMIT
    assert result["runs"][0]["run_id"] == "latest"
    named_ids = [r["run_id"] for r in result["runs"][1:]]
    # Exactly MAX_LIMIT-1 named runs returned (the sorted prefix).
    assert len(named_ids) == MAX_LIMIT - 1
    assert named_ids == [f"run-{i:04d}" for i in range(MAX_LIMIT - 1)]
    assert result.get("runs_truncated") is True
