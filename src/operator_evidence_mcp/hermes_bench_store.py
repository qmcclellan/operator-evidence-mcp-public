"""Read-only reader for StarkGrid Hermes benchmark evidence directories.

Responsibility boundary:
  StarkGrid's ``scripts/bench/run-hermes-epoch-baseline.sh`` produces benchmark
  evidence under an epoch evidence tree.  This module validates, bounds, and
  exposes that evidence read-only.  It is a reader/explainer only.

  It does NOT run benchmarks, invoke StarkGrid scripts, connect to Kafka or
  Docker, start subprocesses, touch the network, follow references to arbitrary
  files, or mutate any evidence file.

Supported evidence layout::

    <bench_root>/<epoch_id>/bench/hermes-baseline-<UTC-timestamp>/
        result.json
        hermes-stage-metrics-summary.json
        (other benchmark files — not read by this reader)

``bench_root`` is configured via OPERATOR_EVIDENCE_BENCH_ROOT (see config.py).
Only ``result.json`` and ``hermes-stage-metrics-summary.json`` are ever opened.
All reads are confined under the resolved benchmark evidence root.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_bench_evidence_root
from .safety import (
    APPROVED_BENCH_METRICS_FILENAME,
    APPROVED_BENCH_RESULT_FILENAME,
    BENCH_SUBDIR,
    DEFAULT_BENCH_LIST_LIMIT,
    DEFAULT_STAGE_LIMIT,
    HERMES_RUN_PREFIX,
    MAX_BENCH_FILE_BYTES,
    MAX_BENCH_LIST_LIMIT,
    MAX_STAGE_LIMIT,
    clamp_limit,
    safe_join,
    structured_error,
    truncate_text,
    validate_slug,
)

# Run-level status codes surfaced to callers (never exceptions).
STATUS_OK = "OK"
STATUS_MISSING_RESULT = "MISSING_RESULT"
STATUS_MISSING_METRICS = "MISSING_METRICS"
STATUS_METRICS_NOT_HARVESTED = "METRICS_NOT_HARVESTED"
STATUS_INCOMPLETE_RUN = "INCOMPLETE_RUN"
STATUS_PARSE_ERROR = "PARSE_ERROR"

# Whitelisted numeric/boolean result fields lifted from result.json.
_RESULT_FIELDS = (
    "produced",
    "classificationCoreCompletedDelta",
    "metadataEnrichedDelta",
    "hermesDlqDelta",
    "metricsHarvested",
    "drained",
)

# Whitelisted stage-timer fields lifted from each stage row.
_STAGE_FIELDS = ("n", "avg", "p50", "p95", "p99", "max")

_SORT_KEYS = frozenset({"avg", "p95", "p99", "max"})


class HermesBenchStore:
    """Read-only reader for Hermes benchmark evidence runs."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_bench_evidence_root()).resolve()

    # ------------------------------------------------------------------
    # Public tool methods
    # ------------------------------------------------------------------

    def list_hermes_benchmark_runs(
        self, epoch_id: str, limit: int | None = None
    ) -> dict[str, Any]:
        """List Hermes benchmark runs for an epoch, newest first.

        Runs are discovered under <bench_root>/<epoch_id>/bench/ by the
        ``hermes-baseline-`` prefix.  Directory names that are not safe slugs
        are silently skipped.  Bounded to ``limit`` (default 10, max 50).
        """
        try:
            epoch_id = validate_slug(epoch_id, "epoch_id")
        except ValueError as exc:
            return structured_error("invalid_epoch_id", str(exc))

        safe_limit = clamp_limit(
            limit, default=DEFAULT_BENCH_LIST_LIMIT, maximum=MAX_BENCH_LIST_LIMIT
        )

        try:
            bench_dir = safe_join(self.root, epoch_id, BENCH_SUBDIR)
        except ValueError:
            return structured_error("invalid_epoch_id", "epoch path escapes evidence root")

        if not bench_dir.is_dir():
            return structured_error("epoch_not_found", "epoch benchmark directory was not found")

        discovered = self._discover_runs(epoch_id, bench_dir)
        truncated = len(discovered) > safe_limit
        runs = [self._run_listing(epoch_id, entry) for entry in discovered[:safe_limit]]

        result: dict[str, Any] = {"epoch_id": epoch_id, "runs": runs}
        if truncated:
            result["runs_truncated"] = True
        return result

    def get_latest_hermes_benchmark(self, epoch_id: str) -> dict[str, Any]:
        """Return the summary of the newest Hermes benchmark run for an epoch.

        "Newest" is the run whose directory-name timestamp is greatest (falling
        back to directory-name order when a timestamp cannot be parsed).
        """
        try:
            epoch_id = validate_slug(epoch_id, "epoch_id")
        except ValueError as exc:
            return structured_error("invalid_epoch_id", str(exc))

        try:
            bench_dir = safe_join(self.root, epoch_id, BENCH_SUBDIR)
        except ValueError:
            return structured_error("invalid_epoch_id", "epoch path escapes evidence root")

        if not bench_dir.is_dir():
            return structured_error("epoch_not_found", "epoch benchmark directory was not found")

        discovered = self._discover_runs(epoch_id, bench_dir)
        if not discovered:
            return structured_error("run_not_found", "no Hermes benchmark runs were found")

        return self._summarize_run(epoch_id, discovered[0])

    def get_hermes_benchmark_summary(self, epoch_id: str, run_id: str) -> dict[str, Any]:
        """Return the summary for one explicitly named Hermes benchmark run."""
        try:
            epoch_id = validate_slug(epoch_id, "epoch_id")
        except ValueError as exc:
            return structured_error("invalid_epoch_id", str(exc))
        try:
            run_id = validate_slug(run_id, "run_id")
        except ValueError as exc:
            return structured_error("invalid_run_id", str(exc))

        try:
            run_dir = safe_join(self.root, epoch_id, BENCH_SUBDIR, run_id)
        except ValueError:
            return structured_error("path_traversal", "path escapes evidence root")

        if not run_dir.is_dir():
            return structured_error("run_not_found", "benchmark run directory was not found")

        return self._summarize_run(epoch_id, self._make_entry(run_id, run_dir))

    def get_hermes_stage_latency(
        self,
        epoch_id: str,
        run_id: str,
        sort_by: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Return a bounded, sorted stage-latency table for one run.

        ``sort_by`` is one of avg|p95|p99|max (default p95).  Stages are sorted
        descending by the requested metric; rows missing that metric sort last.
        Bounded to ``limit`` rows (default 10, max 25).
        """
        try:
            epoch_id = validate_slug(epoch_id, "epoch_id")
        except ValueError as exc:
            return structured_error("invalid_epoch_id", str(exc))
        try:
            run_id = validate_slug(run_id, "run_id")
        except ValueError as exc:
            return structured_error("invalid_run_id", str(exc))

        sort_key = sort_by if sort_by in _SORT_KEYS else "p95"
        safe_limit = clamp_limit(limit, default=DEFAULT_STAGE_LIMIT, maximum=MAX_STAGE_LIMIT)

        try:
            run_dir = safe_join(self.root, epoch_id, BENCH_SUBDIR, run_id)
        except ValueError:
            return structured_error("path_traversal", "path escapes evidence root")

        if not run_dir.is_dir():
            return structured_error("run_not_found", "benchmark run directory was not found")

        warnings: list[str] = []
        metrics, metrics_status = self._load_metrics(run_dir, warnings)

        response: dict[str, Any] = {
            "epoch_id": epoch_id,
            "run_id": run_id,
            "sort_by": sort_key,
            "status": metrics_status,
            "stages": [],
            "warnings": warnings,
        }

        if metrics is None:
            return response

        unit = metrics.get("unit")
        response["unit"] = truncate_text(unit) if isinstance(unit, str) else "ms"

        raw_stages = metrics.get("stages")
        normalized = self._normalize_stages(raw_stages)
        if normalized is None:
            warnings.append("metrics summary has no recognizable 'stages' field")
            response["status"] = STATUS_MISSING_METRICS
            return response

        rows = [self._stage_row(stage) for stage in normalized]
        rows.sort(key=lambda row: self._sort_value(row, sort_key), reverse=True)

        response["stage_count"] = len(rows)
        response["stages"] = rows[:safe_limit]
        if len(rows) > safe_limit:
            response["stages_truncated"] = True
        return response

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _discover_runs(self, epoch_id: str, bench_dir: Path) -> list[dict[str, Any]]:
        """Return valid Hermes run entries under bench_dir, newest first.

        Non-directories, names without the Hermes prefix, invalid slugs, and
        symlink escapes are silently skipped.
        """
        entries: list[dict[str, Any]] = []
        for child in bench_dir.iterdir():
            name = child.name
            if not name.startswith(HERMES_RUN_PREFIX):
                continue
            try:
                validate_slug(name, "run_id")
                run_dir = safe_join(self.root, epoch_id, BENCH_SUBDIR, name)
            except ValueError:
                continue  # invalid slug or symlink escape — skip
            if not run_dir.is_dir():
                continue
            entries.append(self._make_entry(name, run_dir))
        # Newest first: parsed timestamp descending, then name descending as a
        # stable deterministic tiebreak.  Runs without a parseable timestamp
        # sort after those with one.
        entries.sort(key=lambda e: (e["_sortable"], e["run_id"]), reverse=True)
        return entries

    def _make_entry(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        timestamp = self._parse_timestamp(run_id)
        token = run_id[len(HERMES_RUN_PREFIX):] if run_id.startswith(HERMES_RUN_PREFIX) else ""
        return {
            "run_id": run_id,
            "dir": run_dir,
            "timestamp": timestamp,
            # Sortable so that timestamped runs outrank untimestamped ones.
            "_sortable": (timestamp is not None, token),
        }

    @staticmethod
    def _parse_timestamp(run_id: str) -> str | None:
        """Parse the UTC timestamp embedded in a run directory name.

        ``hermes-baseline-20260709T170508Z`` -> ``2026-07-09T17:05:08Z``.
        Returns None when the token is absent or not a valid timestamp.
        """
        if not run_id.startswith(HERMES_RUN_PREFIX):
            return None
        token = run_id[len(HERMES_RUN_PREFIX):]
        try:
            parsed = datetime.strptime(token, "%Y%m%dT%H%M%SZ")
        except ValueError:
            return None
        return parsed.replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _run_listing(self, epoch_id: str, entry: dict[str, Any]) -> dict[str, Any]:
        """Build the per-run listing record (no heavy parsing beyond result.json)."""
        run_dir: Path = entry["dir"]
        result_path = run_dir / APPROVED_BENCH_RESULT_FILENAME
        metrics_path = run_dir / APPROVED_BENCH_METRICS_FILENAME
        has_result = result_path.is_file()
        has_metrics = metrics_path.is_file()

        record: dict[str, Any] = {
            "run_id": entry["run_id"],
            "evidence_path": f"{epoch_id}/{BENCH_SUBDIR}/{entry['run_id']}",
            "timestamp": entry["timestamp"],
            "has_result_json": has_result,
            "has_metrics_summary": has_metrics,
            "modified_time": self._safe_mtime(run_dir),
        }

        if has_result:
            data, _status, _warn = self._load_json(result_path)
            if isinstance(data, dict):
                for field in (
                    "metricsHarvested",
                    "produced",
                    "metadataEnrichedDelta",
                    "hermesDlqDelta",
                ):
                    if field in data:
                        record[field] = data[field]
        return record

    def _summarize_run(self, epoch_id: str, entry: dict[str, Any]) -> dict[str, Any]:
        """Build the shared summary payload for latest / explicit-run tools."""
        run_dir: Path = entry["dir"]
        result_path = run_dir / APPROVED_BENCH_RESULT_FILENAME
        metrics_path = run_dir / APPROVED_BENCH_METRICS_FILENAME

        warnings: list[str] = []
        evidence_files = {
            APPROVED_BENCH_RESULT_FILENAME: result_path.is_file(),
            APPROVED_BENCH_METRICS_FILENAME: metrics_path.is_file(),
        }

        response: dict[str, Any] = {
            "epoch_id": epoch_id,
            "run_id": entry["run_id"],
            "evidence_path": f"{epoch_id}/{BENCH_SUBDIR}/{entry['run_id']}",
            "timestamp": entry["timestamp"],
            "evidence_files": evidence_files,
            "warnings": warnings,
        }

        result, result_status, result_warn = self._load_json(result_path)
        warnings.extend(result_warn)

        if result is None:
            response["status"] = (
                STATUS_MISSING_RESULT
                if result_status == STATUS_MISSING_RESULT
                else result_status
            )
            response["result"] = None
            response["classification"] = "UNKNOWN"
            response["interpretation"] = "result.json is missing or unreadable."
            return response

        result_summary = self._pick_result_fields(result)
        response["result"] = result_summary

        classification = self._classify(result_summary, warnings, result)

        # Metrics harvested / present state feeds run status and top stages.
        harvested = result_summary.get("metricsHarvested")
        status = STATUS_OK
        if not evidence_files[APPROVED_BENCH_METRICS_FILENAME]:
            status = STATUS_MISSING_METRICS
            warnings.append("hermes-stage-metrics-summary.json is missing")
        elif harvested is False:
            status = STATUS_METRICS_NOT_HARVESTED
            warnings.append("result.json reports metricsHarvested=false")

        top_stages = self._top_stages(metrics_path, warnings)
        if top_stages is not None:
            response["top_stages"] = top_stages

        response["status"] = status
        response["classification"] = classification
        response["interpretation"] = self._interpret(result_summary, classification, status)
        return response

    def _pick_result_fields(self, result: dict[str, Any]) -> dict[str, Any]:
        return {field: result[field] for field in _RESULT_FIELDS if field in result}

    def _classify(
        self, summary: dict[str, Any], warnings: list[str], raw: dict[str, Any]
    ) -> str:
        """Classify a run's headline outcome and append DLQ warnings.

        DLQ absolute > 0 with a zero delta is a benign pre-existing backlog, not
        a regression — but it is surfaced as an explicit warning.
        """
        dlq_delta = summary.get("hermesDlqDelta")
        dlq_absolute = raw.get("hermesDlqAbsolute")
        if isinstance(dlq_absolute, (int, float)) and dlq_absolute > 0 and dlq_delta == 0:
            warnings.append(
                f"Hermes DLQ absolute is {dlq_absolute} (pre-existing backlog); "
                "benchmark DLQ delta is 0"
            )

        produced = summary.get("produced")
        if not isinstance(produced, (int, float)):
            return "UNKNOWN"
        if isinstance(dlq_delta, (int, float)) and dlq_delta > 0:
            return "FAILURE"
        if produced <= 0:
            return "FAILURE"

        enriched = summary.get("metadataEnrichedDelta")
        core = summary.get("classificationCoreCompletedDelta")
        if enriched == produced and core == produced and dlq_delta == 0:
            return "SUCCESS"
        return "PARTIAL"

    @staticmethod
    def _interpret(summary: dict[str, Any], classification: str, status: str) -> str:
        produced = summary.get("produced")
        parts = [f"Classification: {classification}."]
        if isinstance(produced, (int, float)):
            parts.append(f"produced={produced}.")
        dlq_delta = summary.get("hermesDlqDelta")
        if dlq_delta == 0:
            parts.append("Hermes DLQ did not increase (delta 0).")
        elif isinstance(dlq_delta, (int, float)):
            parts.append(f"Hermes DLQ increased by {dlq_delta}.")
        if status == STATUS_MISSING_METRICS:
            parts.append("Stage metrics summary is missing.")
        elif status == STATUS_METRICS_NOT_HARVESTED:
            parts.append("Stage metrics were not harvested.")
        return " ".join(parts)

    def _top_stages(self, metrics_path: Path, warnings: list[str]) -> list[dict[str, Any]] | None:
        """Return the top few stages by p95 for the summary payload, or None."""
        if not metrics_path.is_file():
            return None
        metrics, _status, warn = self._load_json(metrics_path)
        warnings.extend(warn)
        if not isinstance(metrics, dict):
            return None
        raw_stages = metrics.get("stages")
        normalized = self._normalize_stages(raw_stages)
        if normalized is None:
            return None
        rows = [self._stage_row(s) for s in normalized]
        rows.sort(key=lambda row: self._sort_value(row, "p95"), reverse=True)
        return rows[:3]

    @staticmethod
    def _normalize_stages(raw_stages: Any) -> list[dict[str, Any]] | None:
        """Normalize stages from either schema shape to a list of stage dicts.

        Two production shapes are accepted:
        - List: [{"name": "stage.name", "n": 100, "avg": ..., "p95": ...}, ...]
        - Dict: {"stage.name": {"count": 100, "avg": ..., "p95": ...}, ...}

        Returns None when the value is neither a list nor a dict.
        Individual malformed entries (non-dict list items; non-dict dict values)
        are silently skipped so one bad stage does not discard the rest.
        """
        if isinstance(raw_stages, list):
            return [s for s in raw_stages if isinstance(s, dict)]
        if isinstance(raw_stages, dict):
            rows: list[dict[str, Any]] = []
            for name, metrics in raw_stages.items():
                if not isinstance(metrics, dict):
                    continue
                entry: dict[str, Any] = {"name": name}
                # Real StarkGrid schema uses "count"; internal contract uses "n".
                if "count" in metrics:
                    entry["n"] = metrics["count"]
                for field in ("avg", "p50", "p95", "p99", "max"):
                    if field in metrics:
                        entry[field] = metrics[field]
                rows.append(entry)
            return rows
        return None

    def _stage_row(self, stage: dict[str, Any]) -> dict[str, Any]:
        row: dict[str, Any] = {"stage": truncate_text(stage.get("name"))}
        for field in _STAGE_FIELDS:
            if field in stage:
                row[field] = stage[field]
        return row

    @staticmethod
    def _sort_value(row: dict[str, Any], key: str) -> float:
        value = row.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return float("-inf")
        return float(value)

    def _load_metrics(
        self, run_dir: Path, warnings: list[str]
    ) -> tuple[dict[str, Any] | None, str]:
        metrics_path = run_dir / APPROVED_BENCH_METRICS_FILENAME
        if not metrics_path.is_file():
            warnings.append("hermes-stage-metrics-summary.json is missing")
            return None, STATUS_MISSING_METRICS
        data, status, warn = self._load_json(metrics_path)
        warnings.extend(warn)
        if data is None:
            return None, status
        harvested = data.get("metricsHarvested")
        if harvested is False:
            warnings.append("metrics summary reports metricsHarvested=false")
            return data, STATUS_METRICS_NOT_HARVESTED
        return data, STATUS_OK

    def _load_json(
        self, path: Path
    ) -> tuple[dict[str, Any] | None, str, list[str]]:
        """Load one approved JSON evidence file defensively.

        Returns ``(data, status, warnings)``.  ``data`` is None on any failure.
        Never raises for missing/oversized/malformed files.  Confinement is
        re-verified against the evidence root after resolving the path.
        """
        filename = path.name
        try:
            candidate = path.resolve()
        except (OSError, ValueError):
            return None, STATUS_PARSE_ERROR, [f"{filename} could not be resolved"]

        if self.root not in candidate.parents and candidate != self.root:
            return None, STATUS_PARSE_ERROR, [f"{filename} escapes evidence root"]

        if not candidate.is_file():
            status = (
                STATUS_MISSING_RESULT
                if filename == APPROVED_BENCH_RESULT_FILENAME
                else STATUS_MISSING_METRICS
            )
            return None, status, [f"{filename} is missing"]

        try:
            size = candidate.stat().st_size
        except OSError:
            return None, STATUS_PARSE_ERROR, [f"{filename} could not be read"]
        if size > MAX_BENCH_FILE_BYTES:
            return None, STATUS_PARSE_ERROR, [f"{filename} exceeds size limit"]

        try:
            raw = candidate.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None, STATUS_PARSE_ERROR, [f"{filename} could not be read"]

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None, STATUS_PARSE_ERROR, [f"{filename} is not valid JSON"]

        if not isinstance(data, dict):
            return None, STATUS_PARSE_ERROR, [f"{filename} is not a JSON object"]
        return data, STATUS_OK, []

    @staticmethod
    def _safe_mtime(path: Path) -> str | None:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        return datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
