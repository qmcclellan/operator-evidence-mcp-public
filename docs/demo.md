# Demo: from noisy logs to answers an AI assistant can check

This walkthrough shows the two public projects working together:

1. [SRE Log Pipeline](https://github.com/qmcclellan/sre-log-pipeline-public) reads a JSONL log stream and distills it into a small, versioned `incident-evidence.json` file.
2. `operator-evidence-mcp` (this repo) exposes that file to an AI assistant through read-only MCP tools, with every read confined to one folder and every answer bounded.

The assistant can answer "what failed, where, and how often?" without shell access, without reading raw logs and without being able to change anything.

## 1. Run the self-contained demo (about 1 minute)

```bash
git clone https://github.com/qmcclellan/operator-evidence-mcp-public
cd operator-evidence-mcp-public
python -m venv .venv && source .venv/bin/activate
python -m pip install -e '.[dev]'
python demo/run_demo.py
```

Expected output, shortened:

```text
Connected to operator-evidence-mcp 0.3.0

13 read-only tools:
  - list_sources
  - search_evidence
  ...
  - get_hermes_stage_latency

=== get_latest_summary("../../etc")
{
  "error": {
    "code": "invalid_source",
    "message": "source must be a safe slug"
  }
}

=== get_incident_summary("sample-service", "latest")
{
  "source": "sample-service",
  "schema_version": "1.0",
  "incident_count": 2,
  ...
}

Demo finished. No files were written.
```

## 2. Produce fresh evidence with SRE Log Pipeline

```bash
git clone https://github.com/qmcclellan/sre-log-pipeline-public
cd sre-log-pipeline-public
python -m src.sre_log_pipeline.main \
  --input tests/fixtures/starkgrid_incidents.jsonl \
  --output-root /tmp/sre-summaries \
  --source-name "Sample Service" \
  --adapter starkgrid
```

This writes `/tmp/sre-summaries/sample-service/latest/incident-evidence.json`.

## 3. Point the MCP server at it and ask an assistant

Add the server to your MCP client (for example Claude Desktop or Claude Code):

```json
{
  "mcpServers": {
    "operator-evidence-mcp": {
      "command": "operator-evidence-mcp",
      "env": {
        "OPERATOR_EVIDENCE_ROOT": "/tmp/sre-summaries"
      }
    }
  }
}
```

Then ask, for example:

- "List the incident runs for sample-service."
- "Summarize the latest incidents for sample-service. Which failure happened most?"
- "Show me incident 1 with its evidence references."

The assistant answers from `get_incident_summary` and `get_incident`. It cannot read `normalized.jsonl`, follow evidence references to other files, or run the pipeline.

## 90-second screen recording plan

| Time | Show | Say |
|------|------|-----|
| 0:00 | README top, test badge | "A read-only MCP server that lets an AI assistant check operations evidence safely." |
| 0:10 | `python demo/run_demo.py`, tool list | "Thirteen tools, all read-only. No shell, no writes, no network calls." |
| 0:30 | Stage latency output | "Benchmark evidence: the slowest pipeline stages by p95." |
| 0:45 | Path-traversal error | "Unsafe input gets a structured error, never a file or a stack trace." |
| 0:55 | SRE Log Pipeline command, then incident summary | "The pipeline turns raw logs into incident evidence, and the server hands it to the assistant." |
| 1:15 | Assistant answering "which failure happened most?" | "The assistant answers from bounded evidence it can't change." |
| 1:25 | GitHub Actions green run | "Tests and the demo run on every push." |
