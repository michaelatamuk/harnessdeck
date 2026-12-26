"""Collection field parsing for ACP configuration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError
from .....core.models.mcp.mcp_server_spec import McpServerSpec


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


def string_sequence(value: Any, name: str, *, allow_empty: bool = True) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigurationError(f"{name} must be a sequence of strings")
    items: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or (not allow_empty and not entry):
            raise ConfigurationError(f"{name} entries must be non-empty strings")
        items.append(entry)
    if not allow_empty and not items:
        raise ConfigurationError(f"{name} must not be empty")
    return tuple(items)


def path_sequence(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigurationError(f"{name} must be a sequence of path strings")
    paths: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or not entry.strip():
            raise ConfigurationError(f"{name} entries must be non-empty path strings")
        paths.append(str(Path(entry).expanduser().resolve()))
    return tuple(paths)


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


__all__ = ["mcp_servers", "path_sequence", "string_map", "string_sequence"]
