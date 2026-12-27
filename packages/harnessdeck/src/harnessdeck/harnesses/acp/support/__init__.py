"""Support helpers for the ACP adapter."""

from .constants import (
    ADAPTER_VERSION,
    CLIENT_NAME,
    CLIENT_TITLE,
    DEFAULT_CANCEL_GRACE_S,
    DEFAULT_CLOSE_TIMEOUT_S,
    DEFAULT_REQUEST_TIMEOUT_S,
    PROTOCOL_VERSION,
    STDIO_LIMIT,
    SUPPORTED_PROTOCOL_VERSIONS,
)
from .serialization import compact_json, json_safe, safe_error_message

__all__ = [
    "ADAPTER_VERSION",
    "CLIENT_NAME",
    "CLIENT_TITLE",
    "DEFAULT_CANCEL_GRACE_S",
    "DEFAULT_CLOSE_TIMEOUT_S",
    "DEFAULT_REQUEST_TIMEOUT_S",
    "PROTOCOL_VERSION",
    "STDIO_LIMIT",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "compact_json",
    "json_safe",
    "safe_error_message",
]
