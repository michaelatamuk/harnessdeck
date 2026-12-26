"""Tiny generic stdio MCP server used by the ``examples/mcp/mcp_tools.py`` example."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("harnessdeck-example-add", log_level="WARNING")


@mcp.tool()
def add_numbers(a: float, b: float) -> float:
    """Add two numbers and return their sum."""
    return a + b


if __name__ == "__main__":
    mcp.run(transport="stdio")
