"""DeepSeek Harness adapter profile for the packaged conformance suite."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext
from harnessdeck.harnesses.deepseek import DeepSeekAdapter
from harnessdeck.testing import ConformanceProfile, ConformanceScenario

REPO_ROOT = Path(__file__).resolve().parents[3]


def fake_python_env(state_path: Path) -> dict[str, str]:
    existing = os.environ.get("PYTHONPATH", "")
    pythonpath = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    return {
        "HARNESSDECK_FAKE_DEEPSEEK_STATE": str(state_path),
        "PYTHONPATH": pythonpath,
    }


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
        "error_codes": ("deepseek_provider_unavailable", "deepseek_error"),
    },
    "tool": {"prompt": "Please run the runtime tool add 4 and 5."},
    "tool_error": {"prompt": "Please run the runtime tool fail now."},
    "approval": {"prompt": "Please needs approval to deploy."},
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
        "model_ids": ("deepseek-v4-flash",),
        "default_model": "deepseek-v4-flash",
        "target_model": "deepseek-v4-flash",
        "supports_effort": False,
    },
}


class _ConfiguredDeepSeekAdapter:
    """Bind one adapter config so ``create()`` needs no arguments."""

    info = DeepSeekAdapter.info

    def __init__(self, config: Mapping[str, Any]) -> None:
        self._config = dict(config)

    def create(self, config: Mapping[str, Any] | None = None) -> Any:
        merged = dict(self._config)
        if config is not None:
            merged.update(config)
        return DeepSeekAdapter().create(merged)


class DeepSeekConformanceProfile(ConformanceProfile):
    """Conformance profile backed by the fake DeepSeek Harness runtime subprocess."""

    harness_name = "deepseek"

    def __init__(self, state_path: Path) -> None:
        self._state_path = state_path
        self._dsh_home = state_path.parent / "dsh-home"

    def release_slow(self) -> None:
        return None

    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        spec = dict(_PROMPTS[kind])
        config: dict[str, Any] = {
            "dsh_home": str(self._dsh_home),
            "provider": "deepseek-official",
            "model": "deepseek-v4-flash",
            "request_timeout_s": 10.0,
            "shutdown_timeout_s": 2.0,
            "env": fake_python_env(self._state_path),
        }
        values: dict[str, Any] = {
            "agent_name": "deepseek-conformance",
            "workspace": ".",
            "instructions": "You are a conformance test agent for HarnessDeck.",
        }
        values.update(context_overrides)
        return ConformanceScenario(
            adapter=_ConfiguredDeepSeekAdapter(config),
            context=HarnessContext(**values),
            **spec,
        )


__all__ = ["DeepSeekConformanceProfile", "fake_python_env"]
