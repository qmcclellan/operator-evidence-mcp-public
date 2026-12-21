# Tool contract

`operator-evidence-mcp` exposes thirteen read-only MCP tools. The tools return evidence context only and do not execute, mutate, ingest, replay, retry, delete, trigger, run benchmarks, or control infrastructure.

Six tools expose fixture-based evidence (original v0.1.x contract). Three tools expose SRE Log Pipeline incident evidence (SRE incident evidence reader, schema version 1.0). Four tools expose StarkGrid Hermes benchmark evidence (Hermes benchmark evidence reader).

> The original nine-tool contract was intentionally superseded by an explicit operator-approved contract change that added the four Hermes benchmark reader tools. The read-only / no-mutation boundary is unchanged.

All safe errors use this shape:

```json
{
  "error": {
    "code": "example_code",
    "message": "public-safe explanation"
  }
}
```

## `list_sources()`

- **Purpose:** List available evidence sources under the configured evidence root.
- **Inputs:** None.
- **Limits:** Only directories containing `source.json` are listed. Source metadata is sanitized and long strings are truncated.
- **Success response shape:**

```json
{
  "sources": [
    {
      "id": "demo-ops",
      "name": "Demo Operations Evidence",
      "description": "Public-safe fixture evidence.",
      "tags": ["fixture", "read-only"]
    }
  ]
}
```

- **Safe error behavior:** If the evidence root is absent, the tool returns an empty `sources` list.
- **Does not:** Create sources, scan arbitrary paths, ingest evidence, or expose local filesystem details.

## `search_evidence(query, limit)`

- **Purpose:** Search summary and run-manifest text for public-safe evidence context.
- **Inputs:**
  - `query` string to match against titles, summaries, snippets, tags, and statuses.
  - `limit` optional integer result limit.
- **Limits:** Path-like queries with absolute paths or traversal are rejected. Limits are clamped to the server maximum. Returned snippets are truncated.
- **Success response shape:**

```json
{
  "query": "latency",
  "limit": 2,
  "results": [
    {
      "source": "demo-ops",
      "kind": "summary",
      "run_id": null,
      "title": "Daily fixture health summary",
      "snippet": "Queue latency stayed within the demo threshold.",
      "tags": ["health", "latency"]
    }
  ]
}
```

- **Safe error behavior:** Unsafe path-like queries return `invalid_query` without reading data outside the evidence root.
- **Does not:** Perform live search, call external services, ingest data, replay runs, retry work, or trigger pipelines.

## `get_latest_summary(source)`

- **Purpose:** Return the latest summary for one evidence source.
- **Inputs:**
  - `source` safe source slug.
- **Limits:** `source` must be a safe slug. The summary path is resolved under the evidence root. Long strings are truncated.
- **Success response shape:**

```json
{
  "source": "demo-ops",
  "summary": {
    "title": "Daily fixture health summary",
    "summary": "All sample checks completed.",
    "snippet": "Queue latency stayed within the demo threshold.",
    "tags": ["health", "latency"],
    "generated_at": "2026-01-16T12:00:00Z"
  }
}
```

- **Safe error behavior:** Invalid sources return `invalid_source`; missing sources return `source_not_found`; missing summaries return `summary_not_found`.
- **Does not:** Generate summaries, update summaries, execute checks, or read arbitrary files.

## `list_runs(source)`

- **Purpose:** List run manifests available for one evidence source.
- **Inputs:**
  - `source` safe source slug.
- **Limits:** `source` must be a safe slug. Only run directories under the source `runs/` directory are inspected. Returned fields are limited to run ID, title, and status.
- **Success response shape:**

```json
{
  "source": "demo-ops",
  "runs": [
    {
      "run_id": "run-2026-01-16",
      "title": "Latency fixture review",
      "status": "complete"
    }
  ]
}
```

- **Safe error behavior:** Invalid sources return `invalid_source`; missing sources return `source_not_found`; absent run directories return an empty `runs` list.
- **Does not:** Start runs, replay runs, retry runs, delete runs, or schedule pipelines.

## `get_run_manifest(source, run_id)`

- **Purpose:** Return one run manifest for an evidence source.
- **Inputs:**
  - `source` safe source slug.
  - `run_id` safe run slug.
- **Limits:** Both identifiers must be safe slugs. The manifest path is resolved under the evidence root. Long strings are truncated.
- **Success response shape:**

```json
{
  "source": "demo-ops",
  "run_id": "run-2026-01-16",
  "manifest": {
    "run_id": "run-2026-01-16",
    "title": "Latency fixture review",
    "status": "complete",
    "tags": ["latency", "trace"]
  }
}
```

- **Safe error behavior:** Invalid identifiers return `invalid_identifier`; missing sources return `source_not_found`; missing manifests return `run_not_found`.
- **Does not:** Modify manifests, execute run steps, replay work, retry work, remove data, or call infrastructure.

## `get_trace_samples(source, limit)`

- **Purpose:** Return a bounded set of trace samples for one evidence source.
- **Inputs:**
  - `source` safe source slug.
  - `limit` optional integer sample limit.
- **Limits:** `source` must be a safe slug. Limits are clamped to the server maximum. Long trace messages are truncated.
- **Success response shape:**

```json
{
  "source": "demo-ops",
  "limit": 2,
  "traces": [
    {
      "trace_id": "trace-demo-001",
      "level": "info",
      "message": "Sample trace message."
    }
  ]
}
```

- **Safe error behavior:** Invalid sources return `invalid_source`; missing sources return `source_not_found`; absent trace files return an empty `traces` list.
- **Does not:** Stream live traces, tail logs, connect to hosts, run shell commands, SSH, control Docker, or trigger external systems.

---

## SRE incident evidence reader — schema version 1.0

These three tools expose read-only incident evidence produced by SRE Log Pipeline. They read only `incident-evidence.json` files from the configured evidence root. They do not invoke SRE Log Pipeline, parse raw logs, reproduce filtering logic, or read `normalized.jsonl`.

The responsibility boundary is: SRE Log Pipeline produces `incident-evidence.json`; these tools validate, bound, and expose it.

`evidenceReferences` returned by `get_incident` are metadata only. They describe where evidence was found during pipeline processing. They do not authorize reading arbitrary source files from the host.

`inputMutation` describes detected input changes during pipeline processing. It is not a proven root cause.

Supported schema version: `1.0`. Unsupported versions return `unsupported_schema_version`.

Approved filenames: `incident-evidence.json` only.

`run_id` may be `"latest"` (maps to `<source>/latest/`) or a named slug (maps to `<source>/runs/<run_id>/`). Absolute paths, `..` traversal, and unsafe slugs are rejected.

### Structured errors for incident tools

In addition to the standard error shape, incident tools may return:

| Code | Meaning |
|------|---------|
| `invalid_source` | source slug is unsafe or escapes the evidence root |
| `source_not_found` | source directory does not exist under the evidence root |
| `invalid_identifier` | run_id slug is unsafe, or index is not an integer |
| `invalid_index` | index is negative or out of range |
| `run_not_found` | `incident-evidence.json` does not exist for this source/run_id |
| `file_too_large` | artifact exceeds the 5 MB size limit |
| `malformed_json` | artifact is not valid JSON |
| `invalid_schema` | wrong top-level type, missing or invalid schemaVersion, incidents not a list, or section type mismatch |
| `unsupported_schema_version` | schemaVersion is not in the supported set |
| `path_traversal` | resolved path escapes the evidence root (symlink or traversal) |

### `list_incident_runs(source)`

- **Purpose:** List runs that have an `incident-evidence.json` artifact for a source.
- **Inputs:**
  - `source` safe source slug.
- **Limits:** Returns `"latest"` first if present, then named run IDs sorted alphabetically. Bounded to 25 entries total. run_id values are safe slugs or the literal `"latest"`.
- **Success response shape:**

```json
{
  "source": "my-source",
  "runs": [
    {"run_id": "latest"},
    {"run_id": "20260101T120000Z"}
  ]
}
```

- **Safe error behavior:** Invalid source returns `invalid_source`; missing source returns `source_not_found`; source with no incident runs returns an empty `runs` list.
- **Does not:** Read artifact content, invoke SRE Log Pipeline, scan arbitrary trees, or expose absolute paths.

### `get_incident_summary(source, run_id)`

- **Purpose:** Return artifact metadata and a bounded incident list from an SRE incident-evidence artifact.
- **Inputs:**
  - `source` safe source slug.
  - `run_id` safe run slug or `"latest"`.
- **Limits:** Incident list is capped at 25 entries. `evidenceReferences` are omitted (use `get_incident` for full detail). Long strings are truncated. File size is limited to 5 MB.
- **Success response shape:**

```json
{
  "source": "my-source",
  "run_id": "latest",
  "schema_version": "1.0",
  "incident_count": 2,
  "runId": "20260101T120000Z",
  "digPlateId": "fixture-plate-001",
  "benchmarkWindow": {"start": "...", "end": "...", "boundary": "inclusive"},
  "metrics": {"finalKafkaLag": 0, "manifestCollisionCount": 2},
  "inputMutation": {"detected": false, "changedInputCount": 0},
  "recordCounts": {"included": 4, "excluded": 1, "missingTimestamp": 0, "invalidTimestamp": 0},
  "incidents": [
    {
      "service": "alpha-service",
      "stage": "parse",
      "failureCode": "PARSE_ERROR",
      "failureAction": "skip",
      "traceId": "trace-alpha-001",
      "occurrences": 3,
      "firstTimestamp": "2026-01-01T11:01:00Z",
      "lastTimestamp": "2026-01-01T11:30:00Z"
    }
  ]
}
```

- Optional fields (`runId`, `digPlateId`, `benchmarkWindow`, `inputMutation`, `recordCounts`) are omitted when absent in the artifact. Zero and false values are preserved.
- When `incident_count` exceeds 25, the response also includes `"incidents_truncated": true`.
- **Safe error behavior:** See structured errors table above. Stack traces, absolute paths, and credentials are never included.
- **Does not:** Invoke SRE Log Pipeline, read `normalized.jsonl`, expose arbitrary files, perform root-cause analysis, or determine mutation causation.

### `get_incident(source, run_id, index)`

- **Purpose:** Return one incident from an SRE incident-evidence artifact by zero-based index.
- **Inputs:**
  - `source` safe source slug.
  - `run_id` safe run slug or `"latest"`.
  - `index` zero-based integer position in the deterministically sorted incident list.
- **Limits:** `index` must be a non-negative integer (not a float, string, or bool). `evidenceReferences` are capped at 5. Long strings are truncated. File size is limited to 5 MB.
- **Ordering:** Incidents are in the order produced by SRE Log Pipeline, sorted by (service, stage, failureCode, failureAction, traceId, sourcePath, sourceType). This order is stable for identical evidence.
- **Success response shape:**

```json
{
  "source": "my-source",
  "run_id": "latest",
  "index": 0,
  "incident_count": 2,
  "incident": {
    "service": "alpha-service",
    "stage": "parse",
    "failureCode": "PARSE_ERROR",
    "failureAction": "skip",
    "traceId": "trace-alpha-001",
    "sourcePath": "alpha.jsonl",
    "sourceType": "jsonl",
    "occurrences": 3,
    "firstTimestamp": "2026-01-01T11:01:00Z",
    "lastTimestamp": "2026-01-01T11:30:00Z",
    "evidenceReferences": [
      {"sourceFile": "alpha.jsonl", "sourceLine": 5}
    ]
  }
}
```

- `evidenceReferences` are metadata only. They describe where evidence was found during pipeline processing. They do not authorize reading those files.
- **Safe error behavior:** Invalid index type returns `invalid_identifier`; negative index returns `invalid_index`; out-of-range index returns `invalid_index` with the available count (no absolute paths).
- **Does not:** Follow `evidenceReferences` to read source files, invoke SRE Log Pipeline, read `normalized.jsonl`, or perform root-cause analysis.

## Hermes benchmark evidence reader (StarkGrid epoch bench evidence)

These four tools expose StarkGrid Hermes benchmark evidence directories read-only. The benchmark evidence root is configured via `OPERATOR_EVIDENCE_BENCH_ROOT` (default: the repo-local `examples/bench-evidence-root`). Runs resolve to `<bench_root>/<epoch_id>/bench/hermes-baseline-*/`.

**Responsibility boundary:** StarkGrid's `scripts/bench/run-hermes-epoch-baseline.sh` produces the evidence. This server validates, bounds, and explains it read-only. It **does not** run benchmarks, invoke StarkGrid scripts, connect to Kafka or Docker, start subprocesses, touch the network, or mutate any evidence file. Only `result.json` and `hermes-stage-metrics-summary.json` are ever opened inside a run directory.

Every run tool returns a `status` field rather than raising on incomplete evidence: `OK`, `MISSING_RESULT`, `MISSING_METRICS`, `METRICS_NOT_HARVESTED`, `INCOMPLETE_RUN`, or `PARSE_ERROR`, plus a `warnings` list. `evidence_path` values are relative to the benchmark evidence root — absolute paths are never returned.

### `list_hermes_benchmark_runs(epoch_id, limit)`

- **Purpose:** List Hermes benchmark runs for an epoch, newest first (by directory-name timestamp).
- **Inputs:** `epoch_id` safe slug; `limit` optional int (default 10, max 50).
- **Limits:** Bounded to `limit` runs; `runs_truncated: true` is set when more exist. Directory names that are not safe slugs or that lack the `hermes-baseline-` prefix are silently skipped.
- **Per-run fields:** `run_id`, `evidence_path` (relative), `timestamp` (parsed ISO or null), `has_result_json`, `has_metrics_summary`, `modified_time`, and, when `result.json` is present, `metricsHarvested`, `produced`, `metadataEnrichedDelta`, `hermesDlqDelta`.
- **Safe error behavior:** Invalid/absolute/traversal `epoch_id` returns `invalid_epoch_id`; unknown epoch returns `epoch_not_found`.

### `get_latest_hermes_benchmark(epoch_id)`

- **Purpose:** Return the summary of the newest Hermes benchmark run for an epoch.
- **Inputs:** `epoch_id` safe slug.
- **Output:** `run_id`, `evidence_path`, `timestamp`, `evidence_files` (presence map), `result` (produced, classificationCoreCompletedDelta, metadataEnrichedDelta, hermesDlqDelta, metricsHarvested, drained — only fields present), `classification` (SUCCESS / PARTIAL / FAILURE / UNKNOWN), `top_stages` (top 3 by p95 when metrics present), `status`, `warnings`, and a concise `interpretation`.
- **Warnings:** Includes a warning when Hermes DLQ has a pre-existing absolute backlog while the benchmark delta is 0, and when metrics are missing or not harvested.
- **Safe error behavior:** `invalid_epoch_id`, `epoch_not_found`, or `run_not_found` (no runs).

### `get_hermes_benchmark_summary(epoch_id, run_id)`

- **Purpose:** Same summary shape as the latest tool, for one explicitly named run.
- **Inputs:** `epoch_id` safe slug; `run_id` safe slug (a `hermes-baseline-*` directory name).
- **Safe error behavior:** `invalid_epoch_id` / `invalid_run_id` for bad slugs, `path_traversal` for an escaping path, `run_not_found` for a missing run directory. Missing/malformed files are reported via `status`, not errors.

### `get_hermes_stage_latency(epoch_id, run_id, sort_by, limit)`

- **Purpose:** Return a bounded, sorted stage-latency table for one run, from `hermes-stage-metrics-summary.json` only.
- **Inputs:** `epoch_id` safe slug; `run_id` safe slug; `sort_by` optional enum `avg|p95|p99|max` (default `p95`, invalid values fall back to `p95`); `limit` optional int (default 10, max 25).
- **Output:** `sort_by`, `unit`, `status`, `warnings`, `stage_count`, and `stages` (each with `stage`, `n`, `avg`, `p50`, `p95`, `p99`, `max`), sorted descending by the requested metric; rows missing that metric sort last. `stages_truncated: true` when more rows exist.
- **Safe error behavior:** `invalid_epoch_id` / `invalid_run_id` / `path_traversal` / `run_not_found`. Missing or not-harvested metrics yield `MISSING_METRICS` / `METRICS_NOT_HARVESTED` with an empty `stages` list, not an exception.
- **Does not:** Read raw traces, `normalized.jsonl`, or any file other than `hermes-stage-metrics-summary.json`.
