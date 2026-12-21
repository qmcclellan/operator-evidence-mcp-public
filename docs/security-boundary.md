# Security boundary

`operator-evidence-mcp` is a read-only MCP server for public-safe evidence fixtures. Its v0.1.1 hardening goal is to make that boundary explicit for reviewers, interviewers, and future maintainers.

## Read-only by design

The server exposes evidence context only. It reads JSON files from a configured evidence root and returns bounded, structured responses. It does not provide tools that write data, mutate state, start jobs, or control infrastructure.

The server does **not** execute:

- workflows or pipelines
- shell commands
- Docker actions
- SSH sessions
- ingestion
- replay
- retry
- deletion
- external triggers

## Evidence-root confinement

File access is restricted to the configured evidence root. Callers provide source and run identifiers, not arbitrary filesystem paths.

The implementation rejects unsafe input by design:

- `source` and `run_id` values must be short safe slugs.
- Path traversal such as `..` is rejected.
- Arbitrary absolute paths are rejected.
- Resolved file paths must remain under the configured evidence root.

These checks prevent a tool caller from using the MCP server as a general local file browser.

## Bounded outputs

Responses are intentionally small and predictable:

- Result limits are clamped to a safe maximum.
- Trace sample limits are clamped to a safe maximum.
- Long snippets, summaries, and messages are truncated.
- Missing sources, missing summaries, and missing runs return structured errors instead of stack traces or local path details.

Structured errors use a stable shape:

```json
{
  "error": {
    "code": "source_not_found",
    "message": "source was not found"
  }
}
```

## Public-safe data expectations

Public examples must not contain customer data, credentials, private paths, private IP addresses, internal hostnames, or environment-specific machine names. Fixtures and documentation should use generic names and placeholder paths only.

## SRE incident evidence reader

The SRE incident evidence reader (`incident_store.py`) adds three read-only tools that expose `incident-evidence.json` artifacts produced by SRE Log Pipeline. The same security principles apply:

- Only `incident-evidence.json` is an approved filename. No other files in a run directory are read.
- `source` and `run_id` must be safe slugs. The literal `"latest"` is accepted as a special `run_id` mapping to the `latest/` directory; it does not bypass slug validation.
- Symlink escapes are rejected at two levels: `safe_join` resolves symlinks and verifies confinement at path construction; `_load_and_validate` re-verifies after resolution.
- Files larger than 5 MB are rejected before reading.
- Incident lists are bounded to 25 entries in `get_incident_summary`. `evidenceReferences` are capped at 5 per incident in `get_incident`.
- `evidenceReferences` in responses are metadata only. They describe where pipeline evidence was found. They do not authorize reading those source files.
- `inputMutation` evidence describes detected input changes. It is not a proven root cause.
- The reader does not invoke SRE Log Pipeline, parse raw logs, read `normalized.jsonl`, or reproduce pipeline business logic.

## Hermes benchmark evidence reader

The Hermes benchmark evidence reader (`hermes_bench_store.py`) adds four read-only tools that expose StarkGrid Hermes benchmark evidence directories. These tools **intentionally superseded** the earlier nine-tool contract via an explicit operator-approved contract change; the read-only boundary is unchanged. The same security principles apply:

- The benchmark evidence root is configured via `OPERATOR_EVIDENCE_BENCH_ROOT` and defaults to the repo-local `examples/bench-evidence-root` — an explicit, safe default, never a live Jarvis path. Point it at a **read-only** export of the epoch evidence tree to inspect real evidence.
- Runs resolve under `<bench_root>/<epoch_id>/bench/hermes-baseline-*/`. `epoch_id` and `run_id` must be safe slugs; absolute paths, `..`, and path separators are rejected.
- Only `result.json` and `hermes-stage-metrics-summary.json` are approved filenames. No other file in a run directory is read. Raw traces and `normalized.jsonl` are never read.
- Symlink escapes are rejected at two levels: `safe_join` verifies confinement at path construction; `_load_json` re-verifies against the root after `path.resolve()`.
- JSON evidence files larger than 5 MB are rejected before reading.
- Run lists are bounded (default 10, max 50); stage-latency rows are bounded (default 10, max 25). `evidence_path` values are returned relative to the benchmark root — absolute paths are never exposed.
- Missing, incomplete, or malformed evidence is reported through a `status` field and `warnings`, never an unhandled exception or a leaked path.
- The reader **never** runs a benchmark, invokes StarkGrid scripts, starts subprocesses, connects to Kafka or Docker, resets offsets, touches topics/groups/DLQ evidence, or mutates any file. It is a reader/explainer only.

## Future adapter requirement

Future private adapters must preserve the same read-only boundary. They may change where evidence is read from, but they must not add mutation tools, execution tools, infrastructure control, ingestion, replay, retry, deletion, or other action-oriented behavior to this server.
