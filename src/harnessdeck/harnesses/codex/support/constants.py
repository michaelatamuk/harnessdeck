"""Shared constants for the Codex app-server adapter."""

from __future__ import annotations

ADAPTER_VERSION = "0.1.0"
APP_SERVER_PROTOCOL_VERSION = "v2"
MIN_CODEX_VERSION = "0.180.0"
CODEX_CLIENT_NAME = "harnessdeck"
CODEX_CLIENT_TITLE = "HarnessDeck"
CODEX_LISTEN_TARGET = "stdio://"
DEFAULT_MODEL_LIST_PAGE_SIZE = 100

__all__ = [
    "ADAPTER_VERSION",
    "APP_SERVER_PROTOCOL_VERSION",
    "CODEX_CLIENT_NAME",
    "CODEX_CLIENT_TITLE",
    "CODEX_LISTEN_TARGET",
    "DEFAULT_MODEL_LIST_PAGE_SIZE",
    "MIN_CODEX_VERSION",
]
