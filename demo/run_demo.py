"""Short end-to-end demo: start the MCP server and call it like an AI assistant would.

Run from the repository root after installing the package:

    python demo/run_demo.py

The script launches `operator-evidence-mcp` over stdio (the same way Claude
Desktop or Claude Code would), lists the tools it exposes, then calls one tool
from each family against the bundled, made-up example evidence. It also shows
that an unsafe request (path traversal) gets a structured error, not a file.
Nothing is written anywhere.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parents[1]
# Hide the server's per-request log lines so the demo output stays readable.
QUIET = open(os.devnull, "w")  # noqa: SIM115


def show(title: str, payload: object) -> None:
    print(f"\n=== {title}")
    print(json.dumps(payload, indent=2)[:1500])


async def call(session: ClientSession, name: str, args: dict | None = None) -> object:
    result = await session.call_tool(name, args or {})
    if result.structuredContent is not None:
        data = result.structuredContent
        # FastMCP wraps non-object returns in {"result": ...}
        return data.get("result", data) if isinstance(data, dict) else data
    text = "".join(getattr(block, "text", "") for block in result.content)
    return json.loads(text) if text else None


async def main() -> None:
    env = dict(os.environ)
    env.setdefault(
        "OPERATOR_EVIDENCE_BENCH_ROOT", str(REPO_ROOT / "examples" / "bench-evidence-root")
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "operator_evidence_mcp"],
        env=env,
    )

    async with stdio_client(params, errlog=QUIET) as (read, write), ClientSession(read, write) as session:
        info = await session.initialize()
        print(f"Connected to {info.serverInfo.name} {info.serverInfo.version}")

        tools = await session.list_tools()
        print(f"\n{len(tools.tools)} read-only tools:")
        for tool in tools.tools:
            print(f"  - {tool.name}")

        # 1. Fixture evidence: what sources exist, and what was the latest run?
        show("list_sources()", await call(session, "list_sources"))
        show(
            'get_latest_summary("demo-ops")',
            await call(session, "get_latest_summary", {"source": "demo-ops"}),
        )

        # 2. Benchmark evidence: which pipeline stages were slowest?
        show(
            'get_hermes_stage_latency("v2-epoch-001", latest run, sort_by="p95", limit=3)',
            await call(
                session,
                "get_hermes_stage_latency",
                {
                    "epoch_id": "v2-epoch-001",
                    "run_id": "hermes-baseline-20260709T170508Z",
                    "sort_by": "p95",
                    "limit": 3,
                },
            ),
        )

        # 3. Safety: a path-traversal attempt is refused with a structured error.
        show(
            'get_latest_summary("../../etc")',
            await call(session, "get_latest_summary", {"source": "../../etc"}),
        )

    # 4. Incident evidence produced by sre-log-pipeline (a second server instance
    #    pointed at the bundled incident-evidence.json example).
    env["OPERATOR_EVIDENCE_ROOT"] = str(REPO_ROOT / "examples" / "incident-evidence-root")
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "operator_evidence_mcp"], env=env
    )
    async with stdio_client(params, errlog=QUIET) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        show(
            'get_incident_summary("sample-service", "latest")',
            await call(
                session,
                "get_incident_summary",
                {"source": "sample-service", "run_id": "latest"},
            ),
        )

    print("\nDemo finished. No files were written.")


if __name__ == "__main__":
    asyncio.run(main())
