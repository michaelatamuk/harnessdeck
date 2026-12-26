"""Subagent definition parsing for the Claude adapter."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError
from .collections import string_sequence
from .scalars import parse_bool, parse_int, required_text


def parse_agents(
    value: Any,
    *,
    allowed_keys: frozenset[str],
    permission_modes: frozenset[str],
) -> Mapping[str, Mapping[str, Any]] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping) or not value:
        raise ConfigurationError("agents must be a non-empty mapping of name to definition")
    result: dict[str, Mapping[str, Any]] = {}
    for name, raw in value.items():
        if not isinstance(name, str) or not name.strip():
            raise ConfigurationError("agents names must be non-empty strings")
        if not isinstance(raw, Mapping):
            raise ConfigurationError(f"agent {name!r} definition must be a mapping")
        unknown = sorted(set(raw) - allowed_keys)
        if unknown:
            raise ConfigurationError(
                f"unknown keys for agent {name!r}: {', '.join(str(key) for key in unknown)}"
            )
        definition = dict(raw)
        required_text(definition.get("description"), f"agents.{name}.description")
        required_text(definition.get("prompt"), f"agents.{name}.prompt")
        for key in ("tools", "disallowedTools", "skills"):
            if definition.get(key) is not None:
                definition[key] = list(
                    string_sequence(definition[key], f"agents.{name}.{key}")
                )
        if definition.get("maxTurns") is not None:
            parse_int(definition["maxTurns"], f"agents.{name}.maxTurns", 1, 10_000)
        if definition.get("background") is not None:
            definition["background"] = parse_bool(
                definition["background"], f"agents.{name}.background"
            )
        if definition.get("memory") is not None and definition["memory"] not in {
            "user",
            "project",
            "local",
        }:
            raise ConfigurationError(f"agents.{name}.memory must be user, project, or local")
        if (
            definition.get("permissionMode") is not None
            and definition["permissionMode"] not in permission_modes
        ):
            raise ConfigurationError(f"agents.{name}.permissionMode is invalid")
        result[name.strip()] = MappingProxyType(definition)
    return MappingProxyType(result)


__all__ = ["parse_agents"]
