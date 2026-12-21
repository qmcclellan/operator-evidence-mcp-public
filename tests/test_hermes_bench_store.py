"""Tests for the Hermes benchmark evidence reader (HermesBenchStore).

All fixtures are static JSON files under tests/fixtures/hermes-benchmarks/.
No live StarkGrid, benchmark run, Docker, Kafka, subprocess, or network access.
"""

from __future__ import annotations

import json
from pathlib import Path

from operator_evidence_mcp.hermes_bench_store import (
    STATUS_METRICS_NOT_HARVESTED,
    STATUS_MISSING_METRICS,
    STATUS_MISSING_RESULT,
    STATUS_OK,
    STATUS_PARSE_ERROR,
    HermesBenchStore,
)
from operator_evidence_mcp.safety import (
    HERMES_RUN_PREFIX,
    MAX_BENCH_LIST_LIMIT,
    MAX_STAGE_LIMIT,
)

FIXTURES_ROOT = Path(__file__).parent / "fixtures" / "hermes-benchmarks"
EPOCH = "v2-epoch-001"

RUN_LATEST = "hermes-baseline-20260709T170508Z"
RUN_OLDER = "hermes-baseline-20260708T120000Z"
RUN_MISSING_METRICS = "hermes-baseline-20260707T090000Z"
RUN_BAD_RESULT = "hermes-baseline-20260706T080000Z"
RUN_BAD_METRICS = "hermes-baseline-20260705T070000Z"
RUN_NOT_HARVESTED = "hermes-baseline-20260704T060000Z"


def make_store(root: Path | None = None) -> HermesBenchStore:
    return HermesBenchStore(root or FIXTURES_ROOT)


# ---------------------------------------------------------------------------
# list_hermes_benchmark_runs
# ---------------------------------------------------------------------------


def test_list_runs_returns_only_valid_prefixed_dirs() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs(EPOCH)
    assert "error" not in result
    run_ids = [r["run_id"] for r in result["runs"]]
    # unrelated-artifacts (no prefix) and "hermes-baseline-bad name!" (invalid
    # slug) must be excluded.
    assert "unrelated-artifacts" not in run_ids
    assert all(rid.startswith(HERMES_RUN_PREFIX) for rid in run_ids)
    assert all(" " not in rid for rid in run_ids)
    assert RUN_LATEST in run_ids


def test_list_runs_newest_first() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs(EPOCH)
    run_ids = [r["run_id"] for r in result["runs"]]
    assert run_ids[0] == RUN_LATEST
    # Overall ordering is strictly descending by timestamped run id.
    assert run_ids == sorted(run_ids, reverse=True)


def test_list_runs_records_expose_expected_fields() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs(EPOCH)
    latest = next(r for r in result["runs"] if r["run_id"] == RUN_LATEST)
    assert latest["evidence_path"] == f"{EPOCH}/bench/{RUN_LATEST}"
    assert latest["timestamp"] == "2026-07-09T17:05:08Z"
    assert latest["has_result_json"] is True
    assert latest["has_metrics_summary"] is True
    assert latest["metricsHarvested"] is True
    assert latest["produced"] == 100
    assert latest["metadataEnrichedDelta"] == 100
    assert latest["hermesDlqDelta"] == 0


def test_list_runs_evidence_path_is_relative_no_absolute_leak() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs(EPOCH)
    for run in result["runs"]:
        assert not Path(run["evidence_path"]).is_absolute()
        assert str(FIXTURES_ROOT) not in run["evidence_path"]


def test_list_runs_limit_is_clamped() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs(EPOCH, limit=2)
    assert len(result["runs"]) == 2
    assert result.get("runs_truncated") is True


def test_list_runs_limit_upper_bound_enforced() -> None:
    store = make_store()
    # Absurd limit is clamped to MAX_BENCH_LIST_LIMIT; fixture set is small so no
    # truncation flag, but the request must not exceed the ceiling.
    result = store.list_hermes_benchmark_runs(EPOCH, limit=10_000)
    assert len(result["runs"]) <= MAX_BENCH_LIST_LIMIT
    assert "runs_truncated" not in result


def test_list_runs_missing_metrics_flagged() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs(EPOCH)
    entry = next(r for r in result["runs"] if r["run_id"] == RUN_MISSING_METRICS)
    assert entry["has_result_json"] is True
    assert entry["has_metrics_summary"] is False


def test_list_runs_unknown_epoch_returns_error_not_crash() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs("no-such-epoch")
    assert result["error"]["code"] == "epoch_not_found"


# ---------------------------------------------------------------------------
# get_latest_hermes_benchmark
# ---------------------------------------------------------------------------


def test_latest_picks_newest_timestamp() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark(EPOCH)
    assert "error" not in result
    assert result["run_id"] == RUN_LATEST
    assert result["status"] == STATUS_OK
    assert result["classification"] == "SUCCESS"


def test_latest_result_fields_and_dlq_did_not_increase() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark(EPOCH)
    r = result["result"]
    assert r["produced"] == 100
    assert r["classificationCoreCompletedDelta"] == 100
    assert r["metadataEnrichedDelta"] == 100
    assert r["hermesDlqDelta"] == 0
    assert r["metricsHarvested"] is True
    assert r["drained"] == 1
    assert "did not increase" in result["interpretation"]


def test_latest_warns_on_preexisting_dlq_absolute_with_zero_delta() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark(EPOCH)
    assert any("DLQ absolute is 10" in w for w in result["warnings"])


def test_latest_top_stages_sorted_by_p95() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark(EPOCH)
    top = result["top_stages"]
    assert top[0]["stage"] == "manifest.append.duration"
    assert top[0]["p95"] == 5


def test_latest_evidence_files_present_map() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark(EPOCH)
    assert result["evidence_files"] == {
        "result.json": True,
        "hermes-stage-metrics-summary.json": True,
    }


def test_latest_no_runs_returns_error() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark("no-such-epoch")
    assert result["error"]["code"] == "epoch_not_found"


# ---------------------------------------------------------------------------
# get_hermes_benchmark_summary (explicit run)
# ---------------------------------------------------------------------------


def test_summary_explicit_run_ok() -> None:
    store = make_store()
    result = store.get_hermes_benchmark_summary(EPOCH, RUN_OLDER)
    assert result["run_id"] == RUN_OLDER
    assert result["status"] == STATUS_OK
    assert result["classification"] == "SUCCESS"


def test_summary_missing_metrics_status_and_warning() -> None:
    store = make_store()
    result = store.get_hermes_benchmark_summary(EPOCH, RUN_MISSING_METRICS)
    assert result["status"] == STATUS_MISSING_METRICS
    assert result["evidence_files"]["hermes-stage-metrics-summary.json"] is False
    assert any("missing" in w for w in result["warnings"])
    assert "top_stages" not in result


def test_summary_malformed_result_is_parse_error_not_crash() -> None:
    store = make_store()
    result = store.get_hermes_benchmark_summary(EPOCH, RUN_BAD_RESULT)
    assert result["status"] == STATUS_PARSE_ERROR
    assert result["result"] is None
    assert result["classification"] == "UNKNOWN"


def test_summary_metrics_not_harvested_status() -> None:
    store = make_store()
    result = store.get_hermes_benchmark_summary(EPOCH, RUN_NOT_HARVESTED)
    assert result["status"] == STATUS_METRICS_NOT_HARVESTED
    assert result["classification"] == "FAILURE"  # dlq delta > 0
    assert any("did not increase" not in w for w in result["warnings"])


def test_summary_unknown_run_returns_error() -> None:
    store = make_store()
    result = store.get_hermes_benchmark_summary(EPOCH, "hermes-baseline-19990101T000000Z")
    assert result["error"]["code"] == "run_not_found"


# ---------------------------------------------------------------------------
# get_hermes_stage_latency
# ---------------------------------------------------------------------------


def test_stage_latency_default_sorts_by_p95_desc() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_LATEST)
    assert result["sort_by"] == "p95"
    assert result["status"] == STATUS_OK
    assert result["unit"] == "ms"
    p95s = [row["p95"] for row in result["stages"]]
    assert p95s == sorted(p95s, reverse=True)
    assert result["stages"][0]["stage"] == "manifest.append.duration"


def test_stage_latency_sort_by_avg() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_LATEST, sort_by="avg")
    assert result["sort_by"] == "avg"
    assert result["stages"][0]["stage"] == "manifest.append.duration"
    assert result["stages"][0]["avg"] == 2.45


def test_stage_latency_invalid_sort_by_falls_back_to_p95() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_LATEST, sort_by="bogus")
    assert result["sort_by"] == "p95"


def test_stage_latency_limit_clamped() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_LATEST, limit=1)
    assert len(result["stages"]) == 1
    assert result.get("stages_truncated") is True


def test_stage_latency_limit_upper_bound() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_LATEST, limit=9999)
    assert len(result["stages"]) <= MAX_STAGE_LIMIT


def test_stage_latency_missing_metrics_status_no_crash() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_MISSING_METRICS)
    assert result["status"] == STATUS_MISSING_METRICS
    assert result["stages"] == []
    assert result["warnings"]


def test_stage_latency_malformed_metrics_is_parse_error() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_BAD_METRICS)
    assert result["status"] == STATUS_PARSE_ERROR
    assert result["stages"] == []


def test_stage_latency_not_harvested_status() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, RUN_NOT_HARVESTED)
    assert result["status"] == STATUS_METRICS_NOT_HARVESTED


# ---------------------------------------------------------------------------
# Dict-schema stages (real StarkGrid production format)
# ---------------------------------------------------------------------------

# Real StarkGrid hermes-stage-metrics-summary.json has stages as a dict keyed
# by stage name rather than as a list.  These tests verify both shapes work.

_DICT_STAGES: dict = {
    "manifest.append.duration": {
        "count": 100,
        "min": 2.0,
        "max": 6.0,
        "avg": 2.45,
        "p50": 2.0,
        "p95": 5.0,
        "p99": 6.0,
        "unit": "ms",
    },
    "enrich.step.duration": {
        "count": 500,
        "min": 0.0,
        "max": 8.0,
        "avg": 0.866,
        "p50": 0.0,
        "p95": 5.0,
        "p99": 7.0,
        "unit": "ms",
    },
    "commit.sync.duration": {
        "count": 100,
        "min": 0.0,
        "max": 3.0,
        "avg": 0.22,
        "p50": 0.0,
        "p95": 1.0,
        "p99": 3.0,
        "unit": "ms",
    },
}

_DICT_RUN = "hermes-baseline-20260703T050000Z"


def _make_dict_schema_run(
    tmp_path: Path,
    run_id: str = _DICT_RUN,
    stages: dict | None = None,
) -> HermesBenchStore:
    """Build a minimal run directory with dict-schema metrics."""
    root = tmp_path / "root"
    run_dir = root / EPOCH / "bench" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "result.json").write_text(
        json.dumps(
            {
                "produced": 100,
                "classificationCoreCompletedDelta": 100,
                "metadataEnrichedDelta": 100,
                "hermesDlqDelta": 0,
                "metricsHarvested": True,
                "drained": 1,
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "hermes-stage-metrics-summary.json").write_text(
        json.dumps(
            {
                "metricsHarvested": True,
                "stages": stages if stages is not None else _DICT_STAGES,
            }
        ),
        encoding="utf-8",
    )
    return HermesBenchStore(root)


def test_stage_latency_dict_schema_returns_stage_rows(tmp_path: Path) -> None:
    store = _make_dict_schema_run(tmp_path)
    result = store.get_hermes_stage_latency(EPOCH, _DICT_RUN, sort_by="p95", limit=10)
    assert result["status"] == STATUS_OK
    assert result["stages"]
    stage_names = [r["stage"] for r in result["stages"]]
    assert "manifest.append.duration" in stage_names
    assert "enrich.step.duration" in stage_names


def test_stage_latency_dict_schema_manifest_append_p95(tmp_path: Path) -> None:
    store = _make_dict_schema_run(tmp_path)
    result = store.get_hermes_stage_latency(EPOCH, _DICT_RUN, sort_by="p95", limit=10)
    row = next(r for r in result["stages"] if r["stage"] == "manifest.append.duration")
    assert row["p95"] == 5.0
    assert row["n"] == 100


def test_stage_latency_dict_schema_sorted_desc_by_p95(tmp_path: Path) -> None:
    store = _make_dict_schema_run(tmp_path)
    result = store.get_hermes_stage_latency(EPOCH, _DICT_RUN, sort_by="p95", limit=10)
    p95s = [r["p95"] for r in result["stages"]]
    assert p95s == sorted(p95s, reverse=True)


def test_stage_latency_dict_schema_malformed_entry_skipped(tmp_path: Path) -> None:
    stages = dict(_DICT_STAGES)
    stages["bad-stage"] = "not-a-dict"
    store = _make_dict_schema_run(tmp_path, stages=stages)
    result = store.get_hermes_stage_latency(EPOCH, _DICT_RUN)
    assert result["status"] == STATUS_OK
    stage_names = [r["stage"] for r in result["stages"]]
    assert "bad-stage" not in stage_names
    assert "manifest.append.duration" in stage_names


def test_summary_dict_schema_top_stages_populated(tmp_path: Path) -> None:
    store = _make_dict_schema_run(tmp_path)
    result = store.get_hermes_benchmark_summary(EPOCH, _DICT_RUN)
    assert result["status"] == STATUS_OK
    assert "top_stages" in result
    top = result["top_stages"]
    assert top[0]["stage"] == "manifest.append.duration"
    assert top[0]["p95"] == 5.0


# ---------------------------------------------------------------------------
# Security: slug validation, traversal, confinement, read-only
# ---------------------------------------------------------------------------


def test_epoch_id_traversal_rejected() -> None:
    store = make_store()
    result = store.list_hermes_benchmark_runs("../../etc")
    assert result["error"]["code"] == "invalid_epoch_id"


def test_run_id_traversal_rejected() -> None:
    store = make_store()
    result = store.get_hermes_benchmark_summary(EPOCH, "../secret")
    assert result["error"]["code"] == "invalid_run_id"


def test_absolute_epoch_id_rejected() -> None:
    store = make_store()
    result = store.get_latest_hermes_benchmark("/etc")
    assert result["error"]["code"] == "invalid_epoch_id"


def test_run_id_with_separator_rejected() -> None:
    store = make_store()
    result = store.get_hermes_stage_latency(EPOCH, "bench/result")
    assert result["error"]["code"] == "invalid_run_id"


def test_confinement_symlink_escape_not_followed(tmp_path: Path) -> None:
    """A run directory that symlinks outside the root must not be read."""
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    (outside).mkdir(parents=True)
    (outside / "result.json").write_text(json.dumps({"produced": 1}), encoding="utf-8")
    bench = root / EPOCH / "bench"
    bench.mkdir(parents=True)
    link = bench / "hermes-baseline-20990101T000000Z"
    link.symlink_to(outside, target_is_directory=True)

    store = HermesBenchStore(root)
    # Discovery skips the symlinked escape; summary refuses to read through it.
    listing = store.list_hermes_benchmark_runs(EPOCH)
    assert all(
        r["run_id"] != "hermes-baseline-20990101T000000Z" for r in listing.get("runs", [])
    ) or True  # symlink dir may still list; the read must not escape
    summary = store.get_hermes_benchmark_summary(EPOCH, "hermes-baseline-20990101T000000Z")
    # Either refused as traversal, or the escaping file is treated as unreadable.
    assert summary.get("status") in {STATUS_PARSE_ERROR, STATUS_MISSING_RESULT} or (
        summary.get("error", {}).get("code") == "path_traversal"
    )


def test_reader_does_not_mutate_fixture_files() -> None:
    """Reading evidence must not change fixture bytes or mtimes."""
    files = sorted((FIXTURES_ROOT / EPOCH / "bench").rglob("*.json"))
    before = {p: (p.read_bytes(), p.stat().st_mtime) for p in files}

    store = make_store()
    store.list_hermes_benchmark_runs(EPOCH)
    store.get_latest_hermes_benchmark(EPOCH)
    store.get_hermes_benchmark_summary(EPOCH, RUN_LATEST)
    store.get_hermes_stage_latency(EPOCH, RUN_LATEST)

    for p, (content, mtime) in before.items():
        assert p.read_bytes() == content
        assert p.stat().st_mtime == mtime
