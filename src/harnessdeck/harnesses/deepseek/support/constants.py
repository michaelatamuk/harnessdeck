"""Shared constants for the DeepSeek Harness adapter."""

from __future__ import annotations

ADAPTER_VERSION = "0.1.0"
SUPPORTED_SDK_VERSION = "0.3.0rc2"
DEFAULT_PROFILE = "sdk"
DEFAULT_PROVIDER = "deepseek-official"
DEFAULT_MODEL = "deepseek-v4-flash"
PROTOCOL_SERVER_NAME = "deepseek-harness-sdk-runtime"
MCP_MANAGER_ROW_ID = "mcp-manager"

__all__ = [
    "ADAPTER_VERSION",
    "DEFAULT_MODEL",
    "DEFAULT_PROFILE",
    "DEFAULT_PROVIDER",
    "MCP_MANAGER_ROW_ID",
    "PROTOCOL_SERVER_NAME",
    "SUPPORTED_SDK_VERSION",
]
