"""Shared configuration helpers for opt-in DeepSeek Harness live tests."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext

LIVE_ENV = "HARNESSDECK_DEEPSEEK_LIVE"


def live_enabled() -> bool:
    return os.getenv(LIVE_ENV, "").strip().lower() in {"1", "true", "yes"}


def live_available() -> bool:
    if importlib.util.find_spec("deepseek_harness") is None:
        return False
    if os.getenv("HARNESSDECK_DEEPSEEK_LIVE_DSH_HOME", "").strip():
        return True
    return bool(os.getenv("DEEPSEEK_API_KEY", "").strip())


def live_home(workspace: Path) -> Path:
    configured = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_DSH_HOME", "").strip()
    if configured:
        path = Path(configured).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    path = workspace / "dsh-home"
    path.mkdir(parents=True, exist_ok=True)
    return path


def live_config(workspace: Path, dsh_home: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "dsh_home": str(dsh_home),
        "cwd": str(workspace),
        "request_timeout_s": 120.0,
        "shutdown_timeout_s": 10.0,
        "initialize_timeout_s": 60.0,
    }
    profile = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_PROFILE", "").strip()
    if profile:
        config["profile"] = profile
    provider = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_PROVIDER", "").strip()
    if provider:
        config["provider"] = provider
    model = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_MODEL", "").strip()
    if model:
        config["model"] = model
    effort = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_EFFORT", "").strip()
    if effort:
        config["reasoning_effort"] = effort
    dsh_bin = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_BIN", "").strip()
    if dsh_bin:
        config["dsh_bin"] = dsh_bin
    base_url = os.getenv("HARNESSDECK_DEEPSEEK_LIVE_BASE_URL", "").strip()
    if base_url:
        config["base_url"] = base_url
    config.update(overrides)
    return config


def live_context(workspace: Path, **overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "deepseek-live",
        "workspace": str(workspace),
        "instructions": "Be brief and follow the requested output format exactly.",
    }
    values.update(overrides)
    return HarnessContext(**values)


__all__ = [
    "LIVE_ENV",
    "live_available",
    "live_config",
    "live_context",
    "live_enabled",
    "live_home",
]
