"""Collection validation helpers for Claude configuration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError


def string_sequence(value: Any, name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigurationError(f"{name} must be a sequence of non-empty strings")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ConfigurationError(f"{name} entries must be non-empty strings")
        text = item.strip()
        if text not in result:
            result.append(text)
    return tuple(result)


def paths(value: Any, name: str) -> tuple[str, ...]:
    entries = string_sequence(value, name)
    return tuple(str(Path(entry).expanduser().resolve()) for entry in entries)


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


def mapping(value: Any, name: str) -> Mapping[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{name} must be a mapping when provided")
    return MappingProxyType(dict(value))


def session_store(value: Any) -> Any:
    if value is None:
        return None
    if not callable(getattr(value, "append", None)) or not callable(getattr(value, "load", None)):
        raise ConfigurationError("session_store must provide callable append and load methods")
    return value


def setting_sources(value: Any) -> tuple[str, ...]:
    sources = string_sequence(value, "setting_sources")
    invalid = sorted(set(sources) - {"user", "project", "local"})
    if invalid:
        raise ConfigurationError(
            f"setting_sources entries must be user, project, or local: {', '.join(invalid)}"
        )
    return sources


__all__ = [
    "mapping",
    "paths",
    "session_store",
    "setting_sources",
    "string_map",
    "string_sequence",
]
