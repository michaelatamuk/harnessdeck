"""Support helpers for the Codex adapter."""

from .constants import ADAPTER_VERSION, MIN_CODEX_VERSION
from .serialization import (
    compact_json,
    content_items_text,
    json_safe,
    parse_tool_result_text,
    safe_error_message,
)
from .versions import check_minimum_version, parse_version

__all__ = [
    "ADAPTER_VERSION",
    "MIN_CODEX_VERSION",
    "check_minimum_version",
    "compact_json",
    "content_items_text",
    "json_safe",
    "parse_tool_result_text",
    "parse_version",
    "safe_error_message",
]
