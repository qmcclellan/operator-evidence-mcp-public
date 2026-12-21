# operator-evidence-mcp

[![tests](https://github.com/qmcclellan/operator-evidence-mcp-public/actions/workflows/test.yml/badge.svg)](https://github.com/qmcclellan/operator-evidence-mcp-public/actions/workflows/test.yml)

`operator-evidence-mcp` is a standalone, public-safe MCP server that exposes static operator evidence fixtures to AI assistants. It is intentionally boring: it reads JSON fixture files from an evidence root and returns bounded, structured responses through thirteen read-only MCP tools.

The default fixture/incident evidence root is `examples/evidence-root` (`OPERATOR_EVIDENCE_ROOT`). The default Hermes benchmark evidence root is `examples/bench-evidence-root` (`OPERATOR_EVIDENCE_BENCH_ROOT`). You can point the server at another tree with either environment variable.

Everything under `examples/` is sample data. `examples/incident-evidence-root` was produced by running [SRE Log Pipeline](https://github.com/qmcclellan/sre-log-pipeline-public) on its own made-up sample log.

## Quick demo

```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -e '.[dev]'
python demo/run_demo.py
```

The demo starts the server over stdio, the same way an AI assistant connects to it, lists the thirteen tools and calls one from each family against the bundled example data. It also shows a path-traversal request being refused with a structured error. Nothing is written. See [`docs/demo.md`](docs/demo.md) for a walkthrough that pairs this server with [SRE Log Pipeline](https://github.com/qmcclellan/sre-log-pipeline-public).

## What this is

- A read-only MCP sidecar for browsing fixture-based operator evidence and SRE incident evidence.
- A small Python project using the official MCP Python SDK and `FastMCP` from `mcp.server.fastmcp`.
- A safe portfolio project with public fixtures only.
- A simple way for assistants to list evidence sources, search summaries/manifests, inspect trace samples, and browse SRE incident evidence produced by `sre-log-pipeline`.

## What this is not

This project does **not** provide write or mutation capabilities. It does not include:

- ingestion
- replay
- retry
- deletion
- Docker control
- SSH access
- n8n triggers
- pipeline execution
- benchmark execution
- Kafka / topic / offset / DLQ access
- live integration adapters

## Safety boundaries

The server is designed for public-safe fixture data:

- All reads stay under the configured evidence root.
- Absolute user paths are rejected.
- `..` traversal is rejected.
- `source` and `run_id` values must be safe slugs.
- Result limits are clamped.
- Long snippets and messages are truncated.
- Missing source or run data returns structured errors instead of local paths or stack traces.

Do not put private paths, IP addresses, hostnames, credentials, or internal environment names in fixtures or public documentation.

See [`docs/security-boundary.md`](docs/security-boundary.md) for the full security boundary.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Run

Run with the bundled example evidence root:

```bash
operator-evidence-mcp
```

Run with a custom evidence root:

```bash
OPERATOR_EVIDENCE_ROOT=/path/to/public/evidence-root operator-evidence-mcp
```

Point the Hermes benchmark tools at a read-only export of the epoch evidence tree:

```bash
OPERATOR_EVIDENCE_BENCH_ROOT=/path/to/readonly/epochs operator-evidence-mcp
```

Print the installed package version without starting a long-running MCP session:

```bash
operator-evidence-mcp --version
```

The configured root should contain source directories with files like:

```text
evidence-root/
  demo-ops/
    source.json
    summaries/latest.json
    runs/run-2026-01-16/manifest.json
    traces.json
```

## Test

```bash
pytest
ruff check .
```

## Tools

Thirteen read-only tools are exported. No mutation, write, or execution tools exist. (The original nine-tool contract was intentionally superseded by an operator-approved contract change adding the four Hermes benchmark reader tools; the read-only boundary is unchanged.)

### Fixture evidence tools (original v0.1.x contract)

- `list_sources()` — list available sources under the evidence root
- `search_evidence(query, limit)` — search summaries and run manifests by text
- `get_latest_summary(source)` — return the latest summary for a source
- `list_runs(source)` — list run manifests available for a source
- `get_run_manifest(source, run_id)` — return one run manifest
- `get_trace_samples(source, limit)` — return a bounded set of trace samples

### SRE incident evidence tools (schema version 1.0)

These three tools expose `incident-evidence.json` artifacts produced by `sre-log-pipeline`.

**Responsibility boundary:** `sre-log-pipeline` produces `incident-evidence.json`. This server validates, bounds, and exposes it read-only. This server does not invoke the pipeline, parse raw logs, read `normalized.jsonl`, or reproduce pipeline business logic. `evidenceReferences` returned by `get_incident` are metadata only — they do not authorize reading arbitrary source files.

- `list_incident_runs(source)` — list runs that have an `incident-evidence.json` artifact; returns `"latest"` first, then named run IDs sorted alphabetically; bounded to 25 entries
- `get_incident_summary(source, run_id)` — return artifact metadata and a bounded incident list (up to 25 incidents); `evidenceReferences` omitted; use `get_incident` for full detail
- `get_incident(source, run_id, index)` — return one incident by zero-based index; `evidenceReferences` included and capped at 5

### Hermes benchmark evidence tools (StarkGrid epoch bench evidence)

These four tools expose StarkGrid Hermes benchmark evidence directories under the benchmark evidence root, resolving `<bench_root>/<epoch_id>/bench/hermes-baseline-*/`.

**Responsibility boundary:** StarkGrid's `scripts/bench/run-hermes-epoch-baseline.sh` produces the evidence. This server validates, bounds, and explains it read-only. It does **not** run benchmarks, invoke StarkGrid scripts, connect to Kafka/Docker, start subprocesses, or mutate any file. Only `result.json` and `hermes-stage-metrics-summary.json` are read. Missing/incomplete/malformed evidence is reported via a `status` field and `warnings`, never an exception.

- `list_hermes_benchmark_runs(epoch_id, limit)` — list runs newest-first; bounded (default 10, max 50)
- `get_latest_hermes_benchmark(epoch_id)` — newest run summary: result fields, classification, top stages by p95, DLQ/metrics warnings, interpretation
- `get_hermes_benchmark_summary(epoch_id, run_id)` — same summary for one named run
- `get_hermes_stage_latency(epoch_id, run_id, sort_by, limit)` — bounded stage-latency table sorted by `avg|p95|p99|max` (default `p95`)

See [`docs/tool-contract.md`](docs/tool-contract.md) for each tool's inputs, limits, response shape, safe error behavior, and explicit non-goals.

## MCP client config example

A minimal public-safe client config is available at [`examples/mcp-client-config.json`](examples/mcp-client-config.json). It uses a generic placeholder evidence root and does not include private machine names, private IP addresses, or internal directories.

## Example tool calls

### `list_sources()`

Response:

```json
{
  "sources": [
    {
      "id": "demo-ops",
      "name": "Demo Operations Evidence",
      "description": "Public-safe fixture evidence for a sample read-only operations sidecar.",
      "tags": ["fixture", "read-only", "operator-evidence"]
    }
  ]
}
```

### `search_evidence("latency", 2)`

Response:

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
      "snippet": "Queue latency stayed within the demo threshold and no retry action was requested.",
      "tags": ["health", "latency", "fixture"]
    },
    {
      "source": "demo-ops",
      "kind": "run_manifest",
      "run_id": "run-2026-01-16",
      "title": "Latency fixture review",
      "snippet": "Latency observations remained below the public demo threshold in trace samples.",
      "tags": ["latency", "trace", "fixture"]
    }
  ]
}
```

### `get_latest_summary("demo-ops")`

Response:

```json
{
  "source": "demo-ops",
  "summary": {
    "title": "Daily fixture health summary",
    "summary": "All sample checks completed for the public fixture dataset.",
    "snippet": "Queue latency stayed within the demo threshold and no retry action was requested.",
    "tags": ["health", "latency", "fixture"],
    "generated_at": "2026-01-16T12:00:00Z"
  }
}
```

### Missing data response

`get_run_manifest("demo-ops", "missing-run")` returns:

```json
{
  "error": {
    "code": "run_not_found",
    "message": "run manifest was not found"
  }
}
```
