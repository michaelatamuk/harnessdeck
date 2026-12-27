"""Minimal stdio MCP server used by openJiuwen MCP integration tests."""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("harnessdeck-fixture")


@mcp.tool()
def add_numbers(a: float, b: float) -> float:
    """Add two numbers and return their sum."""
    return a + b


if __name__ == "__main__":
    pid_file = os.environ.get("HARNESSDECK_MCP_PID_FILE")
    if pid_file:
        Path(pid_file).write_text(str(os.getpid()), encoding="utf-8")
    mcp.run(transport="stdio")
