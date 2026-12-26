"""Mock adapter profile for the packaged conformance suite."""

from __future__ import annotations

from typing import Any

from harnessdeck.core import HarnessContext
from harnessdeck.harnesses.mock import MockAdapter
from harnessdeck.testing import ConformanceProfile, ConformanceScenario

_PROMPTS: dict[str, dict[str, Any]] = {
    "plain": {
        "prompt": "hello harness",
        "expected_text": "Echo: hello harness",
        "follow_up_prompt": "second",
        "follow_up_expected_text": "Echo: second",
    },
    "slow": {"prompt": "slow 0.005 500"},
    "steer": {
        "prompt": "slow 0.01 40",
        "steer_prompt": "focus on tests",
        "steer_expected_contains": "Steered: focus on tests",
    },
    "failure": {"prompt": "fail deliberate", "error_codes": ("mock_failure",)},
    "tool": {"prompt": 'tool:add {"a": 4, "b": 5}'},
    "tool_error": {"prompt": "tool:explode {}"},
    "approval": {"prompt": 'tool:add {"approval": true, "a": 4, "b": 5}'},
    "user_input": {
        "prompt": "ask:What is your favorite color?",
        "expected_text": "User answered: blue",
    },
    "checkpoint_write": {"prompt": "remember cobalt"},
    "checkpoint_read": {
        "prompt": "recall",
        "expected_text": "Memory: cobalt",
        "fresh_expected_text": "Memory: <empty>",
    },
    "models": {
        "prompt": "hello before switch",
        "follow_up_prompt": "hello after switch",
        "model_ids": ("mock-fast", "mock-smart"),
        "default_model": "mock-fast",
        "target_model": "mock-smart",
        "supports_effort": True,
    },
}


class MockConformanceProfile(ConformanceProfile):
    """Conformance profile for the deterministic in-memory mock adapter."""

    harness_name = "mock"

    def __init__(self) -> None:
        self._adapter = MockAdapter()

    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        spec = dict(_PROMPTS[kind])
        context_values: dict[str, Any] = {"workspace": "."}
        context_values.update(context_overrides)
        return ConformanceScenario(
            adapter=self._adapter,
            context=HarnessContext(**context_values),
            **spec,
        )


__all__ = ["MockConformanceProfile"]
