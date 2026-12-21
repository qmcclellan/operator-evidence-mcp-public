"""Command-line entry point."""

from __future__ import annotations

import argparse

from . import __version__
from .server import mcp


def main(argv: list[str] | None = None) -> None:
    """Run the MCP server over stdio."""
    parser = argparse.ArgumentParser(description="Run the read-only operator evidence MCP server.")
    parser.add_argument("--version", action="version", version=f"operator-evidence-mcp {__version__}")
    parser.parse_args(argv)
    mcp.run()


if __name__ == "__main__":
    main()
