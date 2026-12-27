"""Shared constants for the Claude Agent SDK adapter."""

from __future__ import annotations

ADAPTER_VERSION = "0.1.0"
DEFAULT_MCP_SERVER_NAME = "harnessdeck"
MCP_TOOL_PREFIX = f"mcp__{DEFAULT_MCP_SERVER_NAME}__"

__all__ = ["ADAPTER_VERSION", "DEFAULT_MCP_SERVER_NAME", "MCP_TOOL_PREFIX"]
