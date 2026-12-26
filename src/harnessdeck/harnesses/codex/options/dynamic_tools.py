"""Declare portable HostTools as Codex dynamic tools and index their handlers."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.tools.host_tool import HostTool

_TOOL_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def build_dynamic_tool_specs(tools: Sequence[HostTool]) -> list[dict[str, Any]]:
    """Translate HostTools into Codex ``DynamicToolSpec`` function declarations."""

    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tool in tools:
        name = tool.name.strip()
        if _TOOL_NAME.match(name) is None:
            raise ConfigurationError(
                f"codex host tool name {name!r} must match [A-Za-z0-9_-] and be at most 64 chars"
            )
        key = name.lower()
        if key in seen:
            raise ConfigurationError(f"duplicate codex host tool name: {name!r}")
        seen.add(key)
        schema = dict(tool.input_schema) if tool.input_schema else {"type": "object"}
        schema.setdefault("type", "object")
        specs.append(
            {
                "type": "function",
                "name": name,
                "description": tool.description or name,
                "inputSchema": schema,
            }
        )
    return specs


def build_tool_registry(tools: Sequence[HostTool]) -> dict[str, HostTool]:
    """Return an exact-name lookup table for dynamic tool call requests."""

    registry: dict[str, HostTool] = {}
    for tool in tools:
        registry[tool.name.strip()] = tool
    return registry


__all__ = ["build_dynamic_tool_specs", "build_tool_registry"]
