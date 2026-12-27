"""MCP server parsing for the openJiuwen harness adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.mcp.mcp_server_spec import MCP_SERVER_KEYS, McpServerSpec

# Backwards-compatible alias: portable MCP declarations now live in core models.
OpenJiuwenMcpServer = McpServerSpec


def parse_mcp_server(entry: Any) -> McpServerSpec | Any:
    """Normalize a portable mapping/spec, or pass through a native config object."""

    if isinstance(entry, McpServerSpec):
        return entry
    if isinstance(entry, Mapping):
        return McpServerSpec.from_mapping(entry)
    if hasattr(entry, "server_name") and hasattr(entry, "client_type"):
        return entry
    raise ConfigurationError(
        "each mcp_servers entry must be a mapping or an openJiuwen McpServerConfig-like object "
        "(or McpServerSpec)"
    )


__all__ = ["MCP_SERVER_KEYS", "OpenJiuwenMcpServer", "parse_mcp_server"]
