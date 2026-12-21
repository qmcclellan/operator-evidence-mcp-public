"""Read-only fixture store for operator evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import get_evidence_root
from .safety import (
    clamp_limit,
    reject_user_path,
    safe_join,
    structured_error,
    truncate_text,
    validate_slug,
)


class EvidenceStore:
    """Small JSON-file backed read-only evidence store."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_evidence_root()).resolve()

    def list_sources(self) -> dict[str, Any]:
        if not self.root.exists():
            return {"sources": []}
        sources = []
        for child in sorted(self.root.iterdir()):
            if not child.is_dir() or not (child / "source.json").is_file():
                continue
            data = self._read_json(child / "source.json")
            if isinstance(data, dict):
                sources.append(self._public_source(data))
        return {"sources": sources}

    def search_evidence(self, query: str, limit: int | None = None) -> dict[str, Any]:
        try:
            reject_user_path(query, "query")
        except ValueError as exc:
            return structured_error("invalid_query", str(exc))
        safe_limit = clamp_limit(limit)
        needle = query.casefold().strip()
        results: list[dict[str, Any]] = []
        if not needle:
            return {"query": query, "limit": safe_limit, "results": []}
        for source in self.list_sources().get("sources", []):
            source_id = source["id"]
            latest = self.get_latest_summary(source_id)
            documents = []
            if "error" not in latest:
                documents.append({"kind": "summary", **latest["summary"]})
            for run in self.list_runs(source_id).get("runs", []):
                manifest = self.get_run_manifest(source_id, run["run_id"])
                if "error" not in manifest:
                    documents.append({"kind": "run_manifest", **manifest["manifest"]})
            for document in documents:
                haystack = " ".join(
                    str(document.get(field, "")) for field in ("title", "summary", "snippet", "tags", "status")
                ).casefold()
                if needle in haystack:
                    results.append(self._search_result(source_id, document))
                    if len(results) >= safe_limit:
                        return {"query": query, "limit": safe_limit, "results": results}
        return {"query": query, "limit": safe_limit, "results": results}

    def get_latest_summary(self, source: str) -> dict[str, Any]:
        try:
            source = validate_slug(source, "source")
            source_dir = self._source_dir(source)
        except ValueError as exc:
            return structured_error("invalid_source", str(exc))
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")
        path = safe_join(self.root, source, "summaries", "latest.json")
        if not path.is_file():
            return structured_error("summary_not_found", "latest summary was not found")
        return {"source": source, "summary": self._sanitize(self._read_json(path))}

    def list_runs(self, source: str) -> dict[str, Any]:
        try:
            source = validate_slug(source, "source")
            source_dir = self._source_dir(source)
        except ValueError as exc:
            return structured_error("invalid_source", str(exc))
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")
        runs_dir = safe_join(self.root, source, "runs")
        if not runs_dir.is_dir():
            return {"source": source, "runs": []}
        runs = []
        for child in sorted(runs_dir.iterdir()):
            if child.is_dir() and (child / "manifest.json").is_file():
                data = self._sanitize(self._read_json(child / "manifest.json"))
                runs.append({"run_id": child.name, "title": data.get("title"), "status": data.get("status")})
        return {"source": source, "runs": runs}

    def get_run_manifest(self, source: str, run_id: str) -> dict[str, Any]:
        try:
            source = validate_slug(source, "source")
            run_id = validate_slug(run_id, "run_id")
            source_dir = self._source_dir(source)
        except ValueError as exc:
            return structured_error("invalid_identifier", str(exc))
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")
        path = safe_join(self.root, source, "runs", run_id, "manifest.json")
        if not path.is_file():
            return structured_error("run_not_found", "run manifest was not found")
        return {"source": source, "run_id": run_id, "manifest": self._sanitize(self._read_json(path))}

    def get_trace_samples(self, source: str, limit: int | None = None) -> dict[str, Any]:
        try:
            source = validate_slug(source, "source")
            source_dir = self._source_dir(source)
        except ValueError as exc:
            return structured_error("invalid_source", str(exc))
        safe_limit = clamp_limit(limit)
        if not source_dir.is_dir():
            return structured_error("source_not_found", "source was not found")
        path = safe_join(self.root, source, "traces.json")
        if not path.is_file():
            return {"source": source, "limit": safe_limit, "traces": []}
        traces = self._read_json(path)
        if not isinstance(traces, list):
            traces = []
        return {"source": source, "limit": safe_limit, "traces": self._sanitize(traces[:safe_limit])}

    def _source_dir(self, source: str) -> Path:
        return safe_join(self.root, source)

    def _read_json(self, path: Path) -> Any:
        candidate = path.resolve()
        if self.root not in candidate.parents and candidate != self.root:
            raise ValueError("requested path escapes evidence root")
        with candidate.open(encoding="utf-8") as handle:
            return json.load(handle)

    def _sanitize(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(k): self._sanitize(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._sanitize(item) for item in value]
        return truncate_text(value)

    def _public_source(self, data: dict[str, Any]) -> dict[str, Any]:
        return self._sanitize({k: data.get(k) for k in ("id", "name", "description", "tags")})

    def _search_result(self, source: str, document: dict[str, Any]) -> dict[str, Any]:
        return self._sanitize(
            {
                "source": source,
                "kind": document.get("kind"),
                "run_id": document.get("run_id"),
                "title": document.get("title"),
                "snippet": document.get("snippet") or document.get("summary"),
                "tags": document.get("tags", []),
            }
        )
