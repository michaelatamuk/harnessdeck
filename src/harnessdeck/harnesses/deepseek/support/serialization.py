"""JSON-safe conversion and safe error text for DeepSeek."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)(api[_-]?key|authorization|token)\s*[:=]\s*\S+"),
)
_MAX_ERROR_LENGTH = 500


def json_safe(value: Any) -> Any:
    """Convert arbitrary values into JSON-compatible Python values."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return str(value)


def safe_error_message(exc: BaseException | str) -> str:
    """Return bounded, secret-redacted error text."""

    text = str(exc)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    text = " ".join(text.split())
    if len(text) > _MAX_ERROR_LENGTH:
        text = text[: _MAX_ERROR_LENGTH - 3] + "..."
    return text


def compact_json(value: Any) -> str:
    return json.dumps(json_safe(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


__all__ = ["compact_json", "json_safe", "safe_error_message"]
