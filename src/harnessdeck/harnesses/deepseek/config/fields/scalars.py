"""Scalar validation helpers for DeepSeek configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError


def required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{name} must be a non-empty string")
    return value.strip()


def optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return required_text(value, name)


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


def parse_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigurationError(f"{name} must be a boolean")
    return value


def parse_positive_float(value: Any, name: str, *, allow_none: bool = False) -> float | None:
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) <= 0:
        raise ConfigurationError(f"{name} must be a positive number")
    return float(value)


def parse_path(value: Any, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{name} must be a non-empty path string when provided")
    return str(Path(value).expanduser().resolve())


__all__ = [
    "optional_text",
    "parse_bool",
    "parse_int",
    "parse_optional_int",
    "parse_path",
    "parse_positive_float",
    "required_text",
]
