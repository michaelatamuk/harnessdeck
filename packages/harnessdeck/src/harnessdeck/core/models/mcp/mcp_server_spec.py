"""Portable MCP server declaration shared by MCP-capable harness adapters."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ...enums.operations.mcp_transport import McpTransport
from ...errors.system.configuration_error import ConfigurationError

MCP_SERVER_KEYS = frozenset(
    {"name", "transport", "command", "args", "env", "cwd", "url", "headers", "timeout_s"}
)


@dataclass(frozen=True, slots=True)
class McpServerSpec:
    """Portable MCP server declaration independent of any harness SDK."""

    name: str
    transport: McpTransport = McpTransport.STDIO
    command: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    cwd: str | None = None
    url: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    timeout_s: float | None = None

    @classmethod
    def from_value(cls, entry: Any) -> McpServerSpec:
        """Normalize one mapping or existing spec into a portable declaration."""

        if isinstance(entry, cls):
            return entry
        if isinstance(entry, Mapping):
            return cls.from_mapping(entry)
        raise ConfigurationError("each MCP server must be a mapping or McpServerSpec")

    @classmethod
    def from_mapping(cls, entry: Mapping[str, Any]) -> McpServerSpec:
        """Validate and normalize a portable MCP server mapping."""

        values = dict(entry)
        unknown = sorted(set(values) - MCP_SERVER_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown MCP server config keys: {', '.join(unknown)}")
        name = values.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigurationError("MCP server name must be a non-empty string")
        name = name.strip()
        transport_value = values.get("transport", "stdio")
        if not isinstance(transport_value, str):
            raise ConfigurationError("MCP server transport must be a string")
        normalized = {"http": "streamable-http"}.get(transport_value.lower(), transport_value.lower())
        if normalized not in {item.value for item in McpTransport}:
            raise ConfigurationError("MCP server transport must be 'stdio' or 'streamable-http'")
        transport = McpTransport(normalized)

        timeout_s = values.get("timeout_s")
        if timeout_s is not None:
            if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s <= 0:
                raise ConfigurationError("MCP server timeout_s must be a positive number when provided")
            timeout_s = float(timeout_s)

        def string_map(key: str) -> dict[str, str]:
            raw = values.get(key)
            if raw is None:
                return {}
            if not isinstance(raw, Mapping) or any(
                not isinstance(k, str) or not isinstance(v, str) for k, v in raw.items()
            ):
                raise ConfigurationError(f"MCP server {key} must map strings to strings")
            return dict(raw)

        if transport is McpTransport.STDIO:
            if values.get("url") is not None or values.get("headers") is not None:
                raise ConfigurationError("stdio MCP server does not accept url or headers")
            raw_command = values.get("command")
            if isinstance(raw_command, str):
                parts: list[str] = [raw_command] if raw_command else []
            elif isinstance(raw_command, Sequence) and not isinstance(raw_command, (bytes, bytearray)):
                parts = list(raw_command)
                if any(not isinstance(part, str) or not part for part in parts):
                    raise ConfigurationError("MCP server command entries must be non-empty strings")
            else:
                parts = []
            raw_args = values.get("args", ())
            if isinstance(raw_args, (str, bytes)) or not isinstance(raw_args, Sequence):
                raise ConfigurationError("MCP server args must be a sequence of strings")
            if any(not isinstance(arg, str) for arg in raw_args):
                raise ConfigurationError("MCP server args must be a sequence of strings")
            parts.extend(raw_args)
            if not parts:
                raise ConfigurationError("stdio MCP server requires a non-empty command")
            cwd = values.get("cwd")
            if cwd is not None and (not isinstance(cwd, str) or not cwd.strip()):
                raise ConfigurationError("MCP server cwd must be a non-empty string when provided")
            return cls(
                name=name,
                transport=McpTransport.STDIO,
                command=tuple(parts),
                env=string_map("env"),
                cwd=cwd,
                timeout_s=timeout_s,
            )

        if (
            values.get("command") is not None
            or values.get("args") is not None
            or values.get("cwd") is not None
        ):
            raise ConfigurationError(
                "streamable-http MCP server does not accept command, args, or cwd"
            )
        url = values.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ConfigurationError("streamable-http MCP server requires a non-empty url")
        return cls(
            name=name,
            transport=McpTransport.STREAMABLE_HTTP,
            url=url.strip(),
            headers=string_map("headers"),
            timeout_s=timeout_s,
        )


__all__ = ["MCP_SERVER_KEYS", "McpServerSpec"]
