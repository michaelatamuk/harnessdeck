"""JSON-safe conversion and safe error text for the Claude adapter."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)(api[_-]?key|authorization|token)\s*[:=]\s*\S+"),
)
_MAX_ERROR_LENGTH = 500


def json_safe(value: Any) -> Any:
    """Convert SDK/message values into JSON-compatible Python values."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return str(value)


def safe_error_message(exc: BaseException | str) -> str:
    """Return a bounded, secret-redacted error string."""

    text = str(exc)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    text = " ".join(text.split())
    if len(text) > _MAX_ERROR_LENGTH:
        text = text[: _MAX_ERROR_LENGTH - 3] + "..."
    return text or type(exc).__name__


def parse_tool_result_text(content: Any) -> Any:
    """Decode MCP/tool text content back into a Python value when possible."""

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, Mapping) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, str):
                parts.append(item)
            else:
                parts.append(json.dumps(json_safe(item)))
        text = "".join(parts)
    elif isinstance(content, str):
        text = content
    elif content is None:
        return None
    else:
        text = json.dumps(json_safe(content))
    stripped = text.strip()
    if not stripped:
        return ""
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return text


__all__ = ["json_safe", "parse_tool_result_text", "safe_error_message"]
