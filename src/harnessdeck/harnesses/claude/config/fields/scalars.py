"""Scalar validation helpers for Claude configuration."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError

EFFORT_LEVELS = frozenset({"low", "medium", "high", "xhigh", "max"})


def required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{name} must be a non-empty string")
    return value.strip()


def optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return required_text(value, name)


def parse_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    raise ConfigurationError(f"{name} must be a boolean")


def parse_int(value: Any, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError(f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ConfigurationError(f"{name} must be between {minimum} and {maximum}")
    return value


def parse_optional_int(value: Any, name: str, minimum: int, maximum: int) -> int | None:
    if value is None:
        return None
    return parse_int(value, name, minimum, maximum)


def parse_positive_float(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) <= 0:
        raise ConfigurationError(f"{name} must be a positive number when provided")
    return float(value)


def parse_choice(value: Any, name: str, choices: set[str] | frozenset[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ConfigurationError(f"{name} must be one of: {', '.join(sorted(choices))}")
    return value


def parse_optional_choice(
    value: Any, name: str, choices: set[str] | frozenset[str]
) -> str | None:
    if value is None:
        return None
    return parse_choice(value, name, choices)


def parse_path(value: Any, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{name} must be a non-empty path string when provided")
    return str(Path(value).expanduser().resolve())


def parse_cli_path(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError("cli_path must be a non-empty path string when provided")
    return str(Path(value).expanduser())


def parse_session_id(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError("session_id must be a UUID string when provided")
    try:
        return str(uuid.UUID(value.strip()))
    except ValueError:
        raise ConfigurationError("session_id must be a valid UUID string") from None


__all__ = [
    "EFFORT_LEVELS",
    "optional_text",
    "parse_bool",
    "parse_choice",
    "parse_cli_path",
    "parse_int",
    "parse_optional_choice",
    "parse_optional_int",
    "parse_path",
    "parse_positive_float",
    "parse_session_id",
    "required_text",
]
