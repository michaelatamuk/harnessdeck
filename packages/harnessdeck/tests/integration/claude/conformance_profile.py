"""Claude adapter profile for the packaged conformance suite."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harnessdeck import HarnessContext
from harnessdeck.harnesses.claude import ClaudeAdapter
from harnessdeck.testing import ConformanceProfile, ConformanceScenario
from tests.integration.fixtures.claude_fake import FakeClaudeState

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
        "steer_expected_contains": "Steered answer.",
    },
    "failure": {
        "prompt": "please-fail now",
        "error_codes": ("claude_provider_unavailable", "claude_error"),
    },
    "tool": {"prompt": "Please use the tool to add 4 and 5."},
    "tool_error": {"prompt": "Please use the tool explode now"},
    "approval": {"prompt": "Please use the tool to add 4 and 5."},
    "user_input": {
        "prompt": "Please use the tool to add 4 and 5.",
        "expected_text": "The answer is 9.",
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
        "model_ids": ("claude-sonnet-5", "claude-opus-5"),
        "default_model": "claude-sonnet-5",
        "target_model": "claude-opus-5",
        "supports_effort": True,
    },
}


class _ConfiguredClaudeAdapter:
    """Bind one adapter config so ``create()`` needs no arguments."""

    info = ClaudeAdapter.info

    def __init__(self, config: Mapping[str, Any]) -> None:
        self._config = dict(config)

    def create(self, config: Mapping[str, Any] | None = None) -> Any:
        merged = dict(self._config)
        if config is not None:
            merged.update(config)
        return ClaudeAdapter().create(merged)


class ClaudeConformanceProfile(ConformanceProfile):
    """Conformance profile backed by the deterministic fake Claude SDK."""

    harness_name = "claude"

    def __init__(self, state: FakeClaudeState) -> None:
        self._state = state

    def release_slow(self) -> None:
        self._state.release_slow.set()

    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        spec = dict(_PROMPTS[kind])
        config: dict[str, Any] = {}
        if kind == "approval":
            config["require_tool_approval"] = True
        elif kind == "models":
            config["model"] = "claude-sonnet-5"
            config["models"] = [
                {"id": "claude-sonnet-5", "efforts": ["low", "high", "max"]},
                {"id": "claude-opus-5", "efforts": ["low", "high", "max"]},
            ]
        values: dict[str, Any] = {
            "agent_name": "claude-conformance",
            "workspace": ".",
            "instructions": "You are a conformance test agent for HarnessDeck.",
        }
        values.update(context_overrides)
        return ConformanceScenario(
            adapter=_ConfiguredClaudeAdapter(config),
            context=HarnessContext(**values),
            **spec,
        )


__all__ = ["ClaudeConformanceProfile"]
