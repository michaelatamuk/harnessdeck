"""Codex adapter profile for the packaged conformance suite."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext
from harnessdeck.harnesses.codex import CodexAdapter
from harnessdeck.testing import ConformanceProfile, ConformanceScenario

REPO_ROOT = Path(__file__).resolve().parents[3]


def fake_python_env(state_path: Path) -> dict[str, str]:
    existing = os.environ.get("PYTHONPATH", "")
    pythonpath = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    return {
        "HARNESSDECK_FAKE_CODEX_STATE": str(state_path),
        "PYTHONPATH": pythonpath,
    }


def fake_command(config: Any) -> list[str]:
    _ = config
    return [sys.executable, "-m", "tests.integration.fixtures.codex_fake"]


_PROMPTS: dict[str, dict[str, Any]] = {
    "plain": {
        "prompt": "hello conformance",
        "expected_text": "Hello from fake!",
        "follow_up_prompt": "second conformance turn",
        "follow_up_expected_text": "Hello from fake!",
    },
    "slow": {"prompt": "slow working request"},
    "steer": {
        "prompt": "slow working request",
        "steer_prompt": "STEER-TARGET focus on tests",
        "steer_expected_contains": "STEER-TARGET focus on tests",
    },
    "failure": {
        "prompt": "please-fail now",
        "error_codes": ("codex_provider_unavailable", "codex_error"),
    },
    "tool": {"prompt": "Please use the tool to add 4 and 5."},
    "tool_error": {"prompt": "Please use the tool explode now"},
    "approval": {"prompt": "Please use the tool to add 4 and 5."},
    "user_input": {
        "prompt": "Please ask the user which color to pick.",
        "expected_text": "The answer is blue.",
    },
    "checkpoint_write": {"prompt": "remember cobalt"},
    "checkpoint_read": {
        "prompt": "recall",
        "expected_text": "Hello from fake!",
        "fresh_expected_text": "Hello from fake!",
    },
    "models": {
        "prompt": "hello before switch",
        "follow_up_prompt": "hello after switch",
        "model_ids": ("codex-mini", "codex-max"),
        "default_model": "codex-mini",
        "target_model": "codex-max",
        "supports_effort": True,
    },
}


class _ConfiguredCodexAdapter:
    """Bind one adapter config so ``create()`` needs no arguments."""

    info = CodexAdapter.info

    def __init__(self, config: Mapping[str, Any]) -> None:
        self._config = dict(config)

    def create(self, config: Mapping[str, Any] | None = None) -> Any:
        merged = dict(self._config)
        if config is not None:
            merged.update(config)
        return CodexAdapter().create(merged)


class CodexConformanceProfile(ConformanceProfile):
    """Conformance profile backed by the fake Codex app-server subprocess."""

    harness_name = "codex"

    def __init__(self, state_path: Path) -> None:
        self._state_path = state_path

    def release_slow(self) -> None:
        return None

    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        spec = dict(_PROMPTS[kind])
        config: dict[str, Any] = {
            "codex_bin": "codex-fake",
            "model": "codex-mini",
            "approval_policy": "never",
            "request_timeout_s": 10.0,
            "close_timeout_s": 2.0,
            "env": fake_python_env(self._state_path),
        }
        if kind == "approval":
            config["require_tool_approval"] = True
        values: dict[str, Any] = {
            "agent_name": "codex-conformance",
            "workspace": ".",
            "instructions": "You are a conformance test agent for HarnessDeck.",
        }
        values.update(context_overrides)
        return ConformanceScenario(
            adapter=_ConfiguredCodexAdapter(config),
            context=HarnessContext(**values),
            **spec,
        )


__all__ = ["CodexConformanceProfile", "fake_command", "fake_python_env"]
