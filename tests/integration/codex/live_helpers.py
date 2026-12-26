"""Shared configuration helpers for opt-in Codex live tests."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext

LIVE_ENV = "HARNESSDECK_CODEX_LIVE"


def live_enabled() -> bool:
    return os.getenv(LIVE_ENV, "").strip().lower() in {"1", "true", "yes"}


def live_codex_available() -> bool:
    return bool(os.getenv("HARNESSDECK_CODEX_BIN", "").strip() or shutil.which("codex"))


def live_config(workspace: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "cwd": str(workspace),
        "sandbox": "read-only",
        "approval_policy": "never",
        "request_timeout_s": 120.0,
        "close_timeout_s": 10.0,
    }
    codex_bin = os.getenv("HARNESSDECK_CODEX_BIN", "").strip()
    if codex_bin:
        config["codex_bin"] = codex_bin
    live_home = os.getenv("HARNESSDECK_CODEX_LIVE_HOME", "").strip()
    if live_home:
        config["codex_home"] = live_home
    model = os.getenv("HARNESSDECK_CODEX_LIVE_MODEL", "").strip()
    if model:
        config["model"] = model
    config.update(overrides)
    return config


def live_context(workspace: Path, **overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "codex-live",
        "workspace": str(workspace),
        "instructions": "Be brief and follow the requested output format exactly.",
    }
    values.update(overrides)
    return HarnessContext(**values)


__all__ = [
    "LIVE_ENV",
    "live_codex_available",
    "live_config",
    "live_context",
    "live_enabled",
]
