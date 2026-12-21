"""Read-only reader for SRE Log Pipeline incident-evidence.json artifacts.

Responsibility boundary:
  SRE Log Pipeline produces incident-evidence.json.
  This module validates, bounds, and exposes the artifact read-only.
  It does not reproduce SRE Log Pipeline parsing, filtering, deduplication,
  gauge handling, or incident-correlation logic.

Approved filenames: incident-evidence.json only.
Supported schema versions: 1.0
run_id "latest" maps to <source>/latest/incident-evidence.json.
All other run_id slugs map to <source>/runs/<run_id>/incident-evidence.json.
evidenceReferences are metadata only — they do not authorize reading source files.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import get_evidence_root
from .safety import (
    APPROVED_INCIDENT_FILENAME,
    MAX_INCIDENT_FILE_BYTES,
    MAX_LIMIT,
    SUPPORTED_INCIDENT_SCHEMA_VERSIONS,
    safe_join,
    structured_error,
    truncate_text,
    validate_slug,
)

# Cap applied to evidenceReferences when returning a single incident.
_MAX_EVIDENCE_REFS = 5


class IncidentStore:
    """Read-only reader for SRE Log Pipeline incident evidence artifacts."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_evidence_root()).resolve()

    # ------------------------------------------------------------------
    # Public tool methods
    # ------------------------------------------------------------------

    def list_incident_runs(self, source: str) -> dict[str, Any]:
        """List runs that have an incident-evidence artifact for a source.

        Returns "latest" first (if present), then valid named run IDs sorted
        alphabetically.  Named directory names must pass validate_slug — the same
        contract enforced by get_incident_summary and get_incident — so every
        returned run_id is immediately usable by retrieval methods.  Invalid
        directory names are silently skipped.

        "latest" counts toward MAX_LIMIT.  When valid runs exceed MAX_LIMIT,
        only the first MAX_LIMIT entries are returned and "runs_truncated": true
        is added to the response.
        """
        try:
            source = validate_slug(source, "source")
        except ValueError as exc:
            return structured_error("invalid_source", str(exc))
        try:
            source_dir = self._source_dir(source)
        except ValueError:
            return structured_error("invalid_source", "source path escapes evidence root")
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")

        runs: list[dict[str, Any]] = []

        # Check latest/ first (counts toward MAX_LIMIT).
        try:
            latest_path = safe_join(self.root, source, "latest", APPROVED_INCIDENT_FILENAME)
            if latest_path.is_file():
                runs.append({"run_id": "latest"})
        except ValueError:
            pass  # symlink escape in latest/ — silently skip

        # Bounded discovery: collect at most remaining+1 valid named runs.
        # The extra entry (if found) sets runs_truncated without being returned.
        # Invalid slug directories and symlink escapes do not count toward the limit.
        remaining = MAX_LIMIT - len(runs)
        named_runs: list[str] = []
        runs_dir: Path | None = None
        try:
            runs_dir = safe_join(self.root, source, "runs")
        except ValueError:
            pass  # symlink escape for runs/ — skip named runs entirely

        if runs_dir is not None and runs_dir.is_dir():
            for child in sorted(runs_dir.iterdir()):
                if len(named_runs) >= remaining + 1:
                    break
                try:
                    validate_slug(child.name, "run_id")
                    incident_path = safe_join(
                        self.root, source, "runs", child.name, APPROVED_INCIDENT_FILENAME
                    )
                    if child.is_dir() and incident_path.is_file():
                        named_runs.append(child.name)
                except ValueError:
                    pass  # invalid slug or symlink escape — silently skip

        truncated = len(named_runs) > remaining
        runs.extend({"run_id": rid} for rid in named_runs[:remaining])

        result: dict[str, Any] = {"source": source, "runs": runs}
        if truncated:
            result["runs_truncated"] = True
        return result

    def get_incident_summary(self, source: str, run_id: str) -> dict[str, Any]:
        """Return artifact metadata and a bounded incident list (without evidenceReferences).

        Covers: schemaVersion, runId, digPlateId, benchmarkWindow, recordCounts,
        metrics, inputMutation, incidentCount, and up to MAX_LIMIT incident summaries.
        evidenceReferences are omitted here; use get_incident() for full incident detail.
        inputMutation.detected=false is preserved. Zero numeric values are preserved.
        """
        try:
            source = validate_slug(source, "source")
        except ValueError as exc:
            return structured_error("invalid_source", str(exc))
        try:
            run_id = validate_slug(run_id, "run_id")
        except ValueError as exc:
            return structured_error("invalid_identifier", str(exc))
        try:
            source_dir = self._source_dir(source)
        except ValueError:
            return structured_error("invalid_source", "source path escapes evidence root")
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")

        try:
            path = self._resolve_incident_path(source, run_id)
        except ValueError:
            return structured_error("path_traversal", "path escapes evidence root")

        if not path.is_file():
            return structured_error("run_not_found", "incident evidence was not found")

        artifact = self._load_and_validate(path)
        if "error" in artifact:
            return artifact

        raw_incidents: list[Any] = artifact.get("incidents", [])

        incident_summaries = []
        for inc in raw_incidents[:MAX_LIMIT]:
            if not isinstance(inc, dict):
                continue
            incident_summaries.append(
                self._sanitize(
                    {
                        "service": inc.get("service"),
                        "stage": inc.get("stage"),
                        "failureCode": inc.get("failureCode"),
                        "failureAction": inc.get("failureAction"),
                        "traceId": inc.get("traceId"),
                        "occurrences": inc.get("occurrences"),
                        "firstTimestamp": inc.get("firstTimestamp"),
                        "lastTimestamp": inc.get("lastTimestamp"),
                    }
                )
            )

        response: dict[str, Any] = {
            "source": source,
            "run_id": run_id,
            "schema_version": artifact.get("schemaVersion"),
            "incident_count": len(raw_incidents),
            "incidents": incident_summaries,
        }

        if len(raw_incidents) > MAX_LIMIT:
            response["incidents_truncated"] = True

        if "runId" in artifact:
            response["runId"] = truncate_text(artifact["runId"])
        if "digPlateId" in artifact:
            response["digPlateId"] = truncate_text(artifact["digPlateId"])

        bw = artifact.get("benchmarkWindow")
        if isinstance(bw, dict):
            response["benchmarkWindow"] = self._pick_fields(
                bw, ("start", "end", "boundary")
            )
        metrics = artifact.get("metrics")
        if isinstance(metrics, dict):
            response["metrics"] = self._pick_fields(
                metrics, ("finalKafkaLag", "manifestCollisionCount")
            )
        mutation = artifact.get("inputMutation")
        if isinstance(mutation, dict):
            response["inputMutation"] = self._pick_fields(
                mutation, ("detected", "changedInputCount")
            )
        counts = artifact.get("recordCounts")
        if isinstance(counts, dict):
            response["recordCounts"] = self._pick_fields(
                counts, ("included", "excluded", "missingTimestamp", "invalidTimestamp")
            )

        return response

    def get_incident(self, source: str, run_id: str, index: int) -> dict[str, Any]:
        """Return one incident from an artifact by zero-based index.

        Incidents are in the deterministic order produced by SRE Log Pipeline
        (sorted by service, stage, failureCode, failureAction, traceId, sourcePath,
        sourceType). Index 0 is the first incident in that order.
        evidenceReferences are included but capped at _MAX_EVIDENCE_REFS entries.
        evidenceReferences are metadata only; they do not authorize file reads.
        """
        try:
            source = validate_slug(source, "source")
        except ValueError as exc:
            return structured_error("invalid_source", str(exc))
        try:
            run_id = validate_slug(run_id, "run_id")
        except ValueError as exc:
            return structured_error("invalid_identifier", str(exc))

        if not isinstance(index, int) or isinstance(index, bool):
            return structured_error("invalid_identifier", "index must be an integer")
        if index < 0:
            return structured_error("invalid_index", "index must be non-negative")

        try:
            source_dir = self._source_dir(source)
        except ValueError:
            return structured_error("invalid_source", "source path escapes evidence root")
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")

        try:
            path = self._resolve_incident_path(source, run_id)
        except ValueError:
            return structured_error("path_traversal", "path escapes evidence root")

        if not path.is_file():
            return structured_error("run_not_found", "incident evidence was not found")

        artifact = self._load_and_validate(path)
        if "error" in artifact:
            return artifact

        incidents: list[Any] = artifact.get("incidents", [])

        if index >= len(incidents):
            return structured_error(
                "invalid_index",
                f"index {index} is out of range; {len(incidents)} incident(s) available",
            )

        incident = incidents[index]
        if not isinstance(incident, dict):
            return structured_error("invalid_schema", "incident entry is not an object")

        refs = incident.get("evidenceReferences", [])
        capped_refs = refs[:_MAX_EVIDENCE_REFS] if isinstance(refs, list) else []

        full_incident = self._sanitize(
            {
                "service": incident.get("service"),
                "stage": incident.get("stage"),
                "failureCode": incident.get("failureCode"),
                "failureAction": incident.get("failureAction"),
                "traceId": incident.get("traceId"),
                "sourcePath": incident.get("sourcePath"),
                "sourceType": incident.get("sourceType"),
                "occurrences": incident.get("occurrences"),
                "firstTimestamp": incident.get("firstTimestamp"),
                "lastTimestamp": incident.get("lastTimestamp"),
                "evidenceReferences": [
                    self._sanitize(ref) if isinstance(ref, dict) else {}
                    for ref in capped_refs
                ],
            }
        )

        return {
            "source": source,
            "run_id": run_id,
            "index": index,
            "incident_count": len(incidents),
            "incident": full_incident,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _source_dir(self, source: str) -> Path:
        return safe_join(self.root, source)

    def _resolve_incident_path(self, source: str, run_id: str) -> Path:
        """Resolve the incident-evidence.json path for a source and run_id.

        run_id "latest" → <root>/<source>/latest/incident-evidence.json
        other slugs     → <root>/<source>/runs/<run_id>/incident-evidence.json
        Raises ValueError if the resolved path escapes the evidence root.
        """
        if run_id == "latest":
            return safe_join(self.root, source, "latest", APPROVED_INCIDENT_FILENAME)
        return safe_join(self.root, source, "runs", run_id, APPROVED_INCIDENT_FILENAME)

    def _load_and_validate(self, path: Path) -> dict[str, Any]:
        """Load, size-check, parse, and validate an incident artifact.

        Returns the parsed artifact dict on success, or a structured error dict.
        Symlink escape is checked via path.resolve() against self.root.
        """
        try:
            candidate = path.resolve()
        except (OSError, ValueError):
            return structured_error("run_not_found", "incident evidence could not be resolved")

        if self.root not in candidate.parents and candidate != self.root:
            return structured_error("path_traversal", "path escapes evidence root")

        try:
            size = candidate.stat().st_size
        except OSError:
            return structured_error("run_not_found", "incident evidence was not found")

        if size > MAX_INCIDENT_FILE_BYTES:
            return structured_error("file_too_large", "incident evidence file exceeds size limit")

        try:
            raw = candidate.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return structured_error("run_not_found", "incident evidence could not be read")

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return structured_error("malformed_json", "incident evidence is not valid JSON")

        if not isinstance(data, dict):
            return structured_error("invalid_schema", "incident evidence must be a JSON object")

        schema_version = data.get("schemaVersion")
        if schema_version is None:
            return structured_error("invalid_schema", "schemaVersion is missing")
        if schema_version not in SUPPORTED_INCIDENT_SCHEMA_VERSIONS:
            return structured_error(
                "unsupported_schema_version",
                "schema version is not supported",
            )

        incidents = data.get("incidents")
        if not isinstance(incidents, list):
            return structured_error("invalid_schema", "incidents must be a list")

        for item in incidents:
            if not isinstance(item, dict):
                return structured_error("invalid_schema", "incident entry is not an object")

        for key in ("metrics", "inputMutation", "recordCounts", "benchmarkWindow"):
            value = data.get(key)
            if value is not None and not isinstance(value, dict):
                return structured_error("invalid_schema", f"{key} must be an object when present")

        return data

    @staticmethod
    def _pick_fields(raw: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
        """Return only whitelisted fields that actually exist in raw.

        Keys absent from raw are omitted entirely (not invented as null).
        Keys present with an explicit None value are preserved.
        Zero and false are preserved.  String values are truncated.
        Unknown keys in raw that are not in fields are ignored.
        """
        return {k: truncate_text(raw[k]) for k in fields if k in raw}

    def _sanitize(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(k): self._sanitize(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._sanitize(item) for item in value]
        return truncate_text(value)
