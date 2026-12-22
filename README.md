# Operator Evidence MCP

[![tests](https://github.com/qmcclellan/operator-evidence-mcp-public/actions/workflows/test.yml/badge.svg)](https://github.com/qmcclellan/operator-evidence-mcp-public/actions/workflows/test.yml)

**A read-only MCP server that lets an AI assistant answer questions about system health, incidents and benchmarks from saved evidence files, without shell access and without the ability to change anything.**

MCP (Model Context Protocol) is the standard way AI assistants such as Claude connect to outside tools. This server gives an assistant thirteen narrow, read-only tools over a folder of JSON evidence. Every read stays inside that one folder, every answer is size-limited, and bad input gets a clear error instead of a file path or a stack trace.

Built by [Quentin McClellan](https://quentinmcclellan.com) as part of the StarkGrid lab. It pairs with [SRE Log Pipeline](https://github.com/qmcclellan/sre-log-pipeline-public), which turns raw logs into the incident evidence this server serves.

## What it shows

- **Safe AI tooling:** the assistant can look, not touch. No writes, no shell, no network calls, no running pipelines.
- **Input hardening:** path traversal (`../`), absolute paths and unsafe names are rejected with structured errors.
- **Clear contracts:** each tool has documented inputs, limits and error shapes ([`docs/tool-contract.md`](docs/tool-contract.md)).
- **Tested in CI:** lint, 131 tests and the demo run on Python 3.10 and 3.12 on every push and pull request.

## One-minute demo

```bash
git clone https://github.com/qmcclellan/operator-evidence-mcp-public
cd operator-evidence-mcp-public
python -m venv .venv && source .venv/bin/activate
python -m pip install -e '.[dev]'
python demo/run_demo.py
```

The demo starts the server the same way an AI assistant connects to it (MCP over stdio), lists the thirteen tools and calls one from each family against the bundled sample data. Shortened output:

```text
Connected to operator-evidence-mcp 0.3.0

13 read-only tools:
  - list_sources
  - search_evidence
  ...
  - get_hermes_stage_latency

=== get_hermes_stage_latency("v2-epoch-001", latest run, sort_by="p95", limit=3)
{ "stage": "manifest.append.duration", "n": 100, "avg": 2.45, "p95": 5, ... }   (unit: ms)

=== get_latest_summary("../../etc")
{ "error": { "code": "invalid_source", "message": "source must be a safe slug" } }

=== get_incident_summary("sample-service", "latest")
{ "schema_version": "1.0", "incident_count": 2, ... }

Demo finished. No files were written.
```

[`docs/demo.md`](docs/demo.md) walks through the full loop: SRE Log Pipeline turns a log file into `incident-evidence.json`, this server exposes it, and an assistant answers "which failure happened most?" from it.

## How it works

```text
evidence files (JSON)  -->  operator-evidence-mcp  -->  AI assistant (MCP client)
   one folder, read-only       13 bounded tools           asks questions, can't change anything
```

Three tool families:

| Family | Tools | Reads |
|---|---|---|
| Operator evidence | `list_sources`, `search_evidence`, `get_latest_summary`, `list_runs`, `get_run_manifest`, `get_trace_samples` | Summaries, run manifests and trace samples |
| SRE incidents | `list_incident_runs`, `get_incident_summary`, `get_incident` | `incident-evidence.json` from SRE Log Pipeline (schema 1.0) |
| Benchmarks | `list_hermes_benchmark_runs`, `get_latest_hermes_benchmark`, `get_hermes_benchmark_summary`, `get_hermes_stage_latency` | StarkGrid Hermes benchmark results and per-stage latency |

Each family only reads what its producer wrote. The server never runs the pipeline or the benchmark, never parses raw logs and never follows an evidence reference to another file. Missing or broken evidence comes back as a `status` and `warnings`, not an exception.

## Run it with your MCP client

Install as above, then add it to your client config (for example Claude Desktop or Claude Code):

```json
{
  "mcpServers": {
    "operator-evidence-mcp": {
      "command": "operator-evidence-mcp",
      "env": {
        "OPERATOR_EVIDENCE_ROOT": "/path/to/evidence-root"
      }
    }
  }
}
```

| Setting | Default | What it points at |
|---|---|---|
| `OPERATOR_EVIDENCE_ROOT` | `examples/evidence-root` | Operator and incident evidence |
| `OPERATOR_EVIDENCE_BENCH_ROOT` | `examples/bench-evidence-root` | Benchmark evidence (`<epoch>/bench/hermes-baseline-*/`) |

Other commands:

```bash
operator-evidence-mcp            # start the server with the bundled sample data
operator-evidence-mcp --version  # print the version and exit
```

A ready-made client config is in [`examples/mcp-client-config.json`](examples/mcp-client-config.json).

## Tests

```bash
pytest          # 131 tests
ruff check .    # lint
```

The same checks, plus the demo, run in [GitHub Actions](https://github.com/qmcclellan/operator-evidence-mcp-public/actions/workflows/test.yml).

## Safety boundaries

- All reads stay under the configured evidence root.
- Absolute paths and `..` traversal are rejected.
- `source` and `run_id` must be safe slugs.
- Result counts are capped and long text is truncated.
- Errors are structured and never include local paths or stack traces.

Out of scope on purpose: ingestion, replay, retry, deletion, Docker or SSH control, pipeline or benchmark execution, and Kafka access. Full details in [`docs/security-boundary.md`](docs/security-boundary.md).

## About the sample data

Everything under `examples/` is sample data for the demo and tests.

- `examples/evidence-root` is made-up operator evidence.
- `examples/incident-evidence-root` was produced by running SRE Log Pipeline on its own made-up sample log.
- `examples/bench-evidence-root` is a copy of one StarkGrid Hermes benchmark run from my home lab. Its numbers are self-reported and shown as an example of the evidence format, not as a performance claim.

## Example: a missing run

```text
get_run_manifest("demo-ops", "missing-run")
```

```json
{
  "error": {
    "code": "run_not_found",
    "message": "run manifest was not found"
  }
}
```

More request and response examples are in [`docs/tool-contract.md`](docs/tool-contract.md).

## Built with

Python 3.10+, the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`FastMCP`), pytest, ruff and GitHub Actions.

## Author

Quentin McClellan, solo developer and systems architect. More projects and write-ups at [quentinmcclellan.com](https://quentinmcclellan.com).
