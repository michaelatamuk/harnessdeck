"""Map portable MCP server declarations into ACP session MCP entries."""

from __future__ import annotations

import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.mcp.mcp_server_spec import McpServerSpec


def merge_mcp_specs(
    config_specs: Sequence[McpServerSpec], context_specs: Sequence[McpServerSpec]
) -> tuple[McpServerSpec, ...]:
    """Combine config and context MCP specs, rejecting duplicate names."""

    merged: list[McpServerSpec] = []
    seen: set[str] = set()
    for spec in [*config_specs, *context_specs]:
        key = spec.name.strip().lower()
        if key in seen:
            raise ConfigurationError(f"duplicate MCP server name: {spec.name!r}")
        seen.add(key)
        merged.append(spec)
    return tuple(merged)


def _resolve_stdio_command(command: str) -> str:
    candidate = Path(command).expanduser()
    if candidate.is_absolute():
        if not candidate.exists():
            raise ConfigurationError(f"ACP MCP stdio command not found: {command!r}")
        return str(candidate)
    found = shutil.which(command)
    if found is not None:
        return str(Path(found).resolve())
    if candidate.exists():
        return str(candidate.resolve())
    raise ConfigurationError(
        f"ACP MCP stdio command must be an absolute path or on PATH: {command!r}"
    )


def _stdio_entry(spec: McpServerSpec) -> dict[str, Any]:
    if spec.cwd is not None:
        raise ConfigurationError(
            f"ACP stdio MCP server {spec.name!r} cannot set cwd; ACP stdio transport has no cwd field"
        )
    entry: dict[str, Any] = {
        "name": spec.name.strip(),
        "command": _resolve_stdio_command(spec.command[0]),
        "args": list(spec.command[1:]),
        "env": [
            {"name": key, "value": value} for key, value in (spec.env or {}).items()
        ],
    }
    return entry


def _http_entry(spec: McpServerSpec, agent_capabilities: Mapping[str, Any]) -> dict[str, Any]:
    mcp_caps = agent_capabilities.get("mcpCapabilities")
    http_supported = isinstance(mcp_caps, Mapping) and mcp_caps.get("http") is True
    if not http_supported:
        raise ConfigurationError(
            f"ACP agent does not advertise mcpCapabilities.http for MCP server {spec.name!r}"
        )
    if not spec.url:
        raise ConfigurationError(f"MCP server {spec.name!r} requires a url")
    return {
        "type": "http",
        "name": spec.name.strip(),
        "url": spec.url,
        "headers": [
            {"name": key, "value": value} for key, value in (spec.headers or {}).items()
        ],
    }


def build_mcp_servers(
    specs: Sequence[McpServerSpec], agent_capabilities: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Return the ACP ``mcpServers`` array for session setup requests."""

    entries: list[dict[str, Any]] = []
    for spec in specs:
        if spec.transport.value == "stdio":
            entries.append(_stdio_entry(spec))
        else:
            entries.append(_http_entry(spec, agent_capabilities))
    return entries


__all__ = ["build_mcp_servers", "merge_mcp_specs"]
