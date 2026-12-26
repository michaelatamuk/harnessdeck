"""Shared configuration helpers for opt-in ACP live tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext

LIVE_ENV = "HARNESSDECK_ACP_LIVE"


def live_enabled() -> bool:
    return os.getenv(LIVE_ENV, "").strip().lower() in {"1", "true", "yes"}


def _string_list(raw: str) -> list[str] | None:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list) or any(not isinstance(item, str) for item in parsed):
        return None
    return parsed


def live_command() -> list[str] | None:
    command_raw = os.getenv("HARNESSDECK_ACP_LIVE_COMMAND", "").strip()
    if command_raw:
        parsed = _string_list(command_raw)
        return parsed if parsed else None
    binary = os.getenv("HARNESSDECK_ACP_LIVE_BIN", "").strip()
    if not binary:
        return None
    command = [binary]
    args_raw = os.getenv("HARNESSDECK_ACP_LIVE_ARGS", "").strip()
    if args_raw:
        args = _string_list(args_raw)
        if args is None:
            return None
        command.extend(args)
    return command


def live_available() -> bool:
    return live_enabled() and live_command() is not None


def live_config(workspace: Path, **overrides: Any) -> dict[str, Any]:
    command = live_command() or []
    config: dict[str, Any] = {
        "acp_command": tuple(command),
        "cwd": str(workspace),
        "request_timeout_s": 120.0,
        "cancel_grace_s": 15.0,
        "close_timeout_s": 10.0,
    }
    config.update(overrides)
    return config


def live_context(workspace: Path, **overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "acp-live",
        "workspace": str(workspace),
        "instructions": "Be brief and follow the requested output format exactly.",
    }
    values.update(overrides)
    return HarnessContext(**values)


__all__ = [
    "LIVE_ENV",
    "live_available",
    "live_command",
    "live_config",
    "live_context",
    "live_enabled",
]
