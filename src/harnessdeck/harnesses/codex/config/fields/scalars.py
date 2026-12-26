"""Scalar validation helpers for Codex configuration."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError

SANDBOX_MODES = frozenset({"read-only", "workspace-write", "danger-full-access"})
APPROVAL_POLICIES = frozenset({"untrusted", "on-request", "never"})
_SANDBOX_ALIASES = {"full-access": "danger-full-access"}
_GRANULAR_REQUIRED = frozenset({"mcp_elicitations", "rules", "sandbox_approval"})
_GRANULAR_OPTIONAL = frozenset({"request_permissions", "skill_approval"})


def required_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{name} must be a non-empty string")
    return value.strip()


def optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return required_text(value, name)


def optional_callable(value: Any, name: str) -> Any:
    if value is None:
        return None
    if not callable(value):
        raise ConfigurationError(f"{name} must be callable")
    return value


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


def parse_sandbox(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError("sandbox must be read-only, workspace-write, or danger-full-access")
    normalized = _SANDBOX_ALIASES.get(value.strip(), value.strip())
    if normalized not in SANDBOX_MODES:
        raise ConfigurationError("sandbox must be read-only, workspace-write, or danger-full-access")
    return normalized


def parse_approval_policy(value: Any) -> Any:
    if isinstance(value, str) and value in APPROVAL_POLICIES:
        return value
    if isinstance(value, Mapping):
        granular = value.get("granular")
        if not isinstance(granular, Mapping):
            raise ConfigurationError("approval_policy mapping must contain a granular mapping")
        keys = set(granular)
        missing = sorted(_GRANULAR_REQUIRED - keys)
        if missing:
            raise ConfigurationError(
                f"approval_policy granular is missing keys: {', '.join(missing)}"
            )
        unknown = sorted(keys - _GRANULAR_REQUIRED - _GRANULAR_OPTIONAL)
        if unknown:
            raise ConfigurationError(
                f"approval_policy granular has unknown keys: {', '.join(unknown)}"
            )
        cleaned: dict[str, bool] = {}
        for key in sorted(keys):
            item = granular[key]
            if not isinstance(item, bool):
                raise ConfigurationError(f"approval_policy granular.{key} must be a boolean")
            cleaned[key] = item
        return {"granular": cleaned}
    raise ConfigurationError(
        "approval_policy must be untrusted, on-request, never, or a granular mapping"
    )


__all__ = [
    "APPROVAL_POLICIES",
    "SANDBOX_MODES",
    "optional_callable",
    "optional_text",
    "parse_approval_policy",
    "parse_bool",
    "parse_int",
    "parse_path",
    "parse_positive_float",
    "parse_sandbox",
    "required_text",
]
