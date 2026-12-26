"""JSON-safe conversion and bounded error-message helpers."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from datetime import date, datetime
from enum import Enum
from typing import Any


def as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return value
    if value is None:
        return None
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            dumped = model_dump()
        except Exception:  # pragma: no cover - defensive
            return None
        if isinstance(dumped, Mapping):
            return dumped
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return None


def json_safe(value: Any, *, depth: int = 0) -> Any:
    """Convert harness SDK objects into bounded JSON-safe values for events."""

    if depth > 6:
        return shorten(str(value))
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    if isinstance(value, Mapping):
        return {
            str(key): json_safe(item, depth=depth + 1)
            for key, item in list(value.items())[:64]
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        return [json_safe(item, depth=depth + 1) for item in items[:64]]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        try:
            return json_safe(dataclasses.asdict(value), depth=depth + 1)
        except Exception:  # pragma: no cover - defensive
            return shorten(str(value))
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            return json_safe(model_dump(), depth=depth + 1)
        except Exception:  # pragma: no cover - defensive
            return shorten(str(value))
    return shorten(str(value))


def parse_tool_args(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value
    return json_safe(value)


def usage_tokens(payload: Mapping[str, Any]) -> tuple[int, int]:
    usage = as_mapping(payload.get("usage_metadata")) or as_mapping(payload.get("usage")) or payload
    input_tokens = safe_int(usage.get("input_tokens", usage.get("prompt_tokens", 0)))
    output_tokens = safe_int(usage.get("output_tokens", usage.get("completion_tokens", 0)))
    return max(0, input_tokens), max(0, output_tokens)


def safe_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    return 0


def shorten(value: str, limit: int = 500) -> str:
    compact = " ".join(value.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def safe_error_message(exc: BaseException) -> str:
    return shorten(str(exc)) or type(exc).__name__
