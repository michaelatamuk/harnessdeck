"""MCP server field parsing for the Claude adapter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .....core.enums.operations.mcp_transport import McpTransport
from .....core.errors.system.configuration_error import ConfigurationError
from .....core.models.mcp.mcp_server_spec import McpServerSpec


def mcp_servers(value: Any) -> tuple[McpServerSpec, ...]:
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
        raise ConfigurationError("mcp_servers must be a sequence of server declarations")
    servers: list[McpServerSpec] = []
    names: set[str] = set()
    for entry in value:
        server = McpServerSpec.from_value(entry)
        validate_mcp_server(server)
        normalized = server.name.strip().lower()
        if normalized in names:
            raise ConfigurationError(f"duplicate MCP server name: {server.name!r}")
        names.add(normalized)
        servers.append(server)
    return tuple(servers)


def validate_mcp_server(server: McpServerSpec) -> None:
    if not server.name.strip():
        raise ConfigurationError("each MCP server must declare a non-empty name")
    if server.transport is McpTransport.STDIO and server.cwd is not None:
        raise ConfigurationError(
            f"Claude stdio MCP server {server.name!r} does not support cwd; "
            "use an absolute script path in command instead"
        )
    if server.timeout_s is not None and server.timeout_s < 1.0:
        raise ConfigurationError(
            f"Claude MCP server {server.name!r} timeout_s must be at least 1 second "
            "(mapped to toolTimeoutMs)"
        )


__all__ = ["mcp_servers", "validate_mcp_server"]
