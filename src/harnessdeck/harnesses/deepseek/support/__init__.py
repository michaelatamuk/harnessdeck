"""Support helpers for the DeepSeek Harness adapter."""

from .constants import (
    ADAPTER_VERSION,
    DEFAULT_MODEL,
    DEFAULT_PROFILE,
    DEFAULT_PROVIDER,
    MCP_MANAGER_ROW_ID,
    PROTOCOL_SERVER_NAME,
    SUPPORTED_SDK_VERSION,
)
from .sdk import load_deepseek_sdk
from .serialization import compact_json, json_safe, safe_error_message

__all__ = [
    "ADAPTER_VERSION",
    "DEFAULT_MODEL",
    "DEFAULT_PROFILE",
    "DEFAULT_PROVIDER",
    "MCP_MANAGER_ROW_ID",
    "PROTOCOL_SERVER_NAME",
    "SUPPORTED_SDK_VERSION",
    "compact_json",
    "json_safe",
    "load_deepseek_sdk",
    "safe_error_message",
]
