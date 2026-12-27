"""Collection and MCP field parsing for Codex configuration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError
from .....core.models.mcp.mcp_server_spec import McpServerSpec


def mapping(value: Any, name: str) -> Mapping[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{name} must be a mapping when provided")
    return MappingProxyType(dict(value))


def string_map(value: Any, name: str) -> Mapping[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{name} must map strings to strings")
    result: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(item, str):
            raise ConfigurationError(f"{name} must map strings to strings")
        result[key] = item
    return MappingProxyType(result)


def mcp_servers(value: Any) -> tuple[McpServerSpec, ...]:
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
        raise ConfigurationError("mcp_servers must be a sequence of server declarations")
    servers: list[McpServerSpec] = []
    names: set[str] = set()
    for entry in value:
        server = McpServerSpec.from_value(entry)
        normalized = server.name.strip().lower()
        if normalized in names:
            raise ConfigurationError(f"duplicate MCP server name: {server.name!r}")
        names.add(normalized)
        servers.append(server)
    return tuple(servers)


__all__ = ["mapping", "mcp_servers", "string_map"]
