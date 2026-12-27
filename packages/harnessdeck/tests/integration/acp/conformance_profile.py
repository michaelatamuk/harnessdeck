"""ACP adapter profile for the packaged conformance suite."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext
from harnessdeck.harnesses.acp import AcpAdapter
from harnessdeck.testing import ConformanceProfile, ConformanceScenario

REPO_ROOT = Path(__file__).resolve().parents[3]
FAKE_ACP_MODULE = "tests.integration.fixtures.acp_fake"


def fake_acp_env(state_path: Path) -> dict[str, str]:
    existing = os.environ.get("PYTHONPATH", "")
    pythonpath = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    return {
        "HARNESSDECK_FAKE_ACP_STATE": str(state_path),
        "PYTHONPATH": pythonpath,
    }


def fake_acp_command() -> list[str]:
    return [sys.executable, "-m", FAKE_ACP_MODULE]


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
        "error_codes": ("acp_provider_unavailable", "acp_error"),
    },
    "tool": {"prompt": "Please run the tool add 4 and 5."},
    "tool_error": {"prompt": "Please run the tool fail now."},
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
        "model_ids": ("fake-model",),
        "default_model": "fake-model",
        "target_model": "fake-model",
        "supports_effort": False,
    },
}


class _ConfiguredAcpAdapter:
    """Bind one adapter config so ``create()`` needs no arguments."""

    info = AcpAdapter.info

    def __init__(self, config: Mapping[str, Any]) -> None:
        self._config = dict(config)

    def create(self, config: Mapping[str, Any] | None = None) -> Any:
        merged = dict(self._config)
        if config is not None:
            merged.update(config)
        return AcpAdapter().create(merged)


class AcpConformanceProfile(ConformanceProfile):
    """Conformance profile backed by the fake ACP agent subprocess."""

    harness_name = "acp"

    def __init__(self, state_path: Path) -> None:
        self._state_path = state_path

    def release_slow(self) -> None:
        return None

    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        spec = dict(_PROMPTS[kind])
        config: dict[str, Any] = {
            "acp_command": fake_acp_command(),
            "request_timeout_s": 10.0,
            "cancel_grace_s": 5.0,
            "close_timeout_s": 2.0,
            "env": fake_acp_env(self._state_path),
        }
        values: dict[str, Any] = {
            "agent_name": "acp-conformance",
            "workspace": ".",
            "instructions": "You are a conformance test agent for HarnessDeck.",
        }
        values.update(context_overrides)
        return ConformanceScenario(
            adapter=_ConfiguredAcpAdapter(config),
            context=HarnessContext(**values),
            **spec,
        )


__all__ = ["AcpConformanceProfile", "fake_acp_command", "fake_acp_env"]
