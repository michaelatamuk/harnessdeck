"""openJiuwen adapter profile for the packaged conformance suite."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from harnessdeck.testing import ConformanceProfile, ConformanceScenario
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for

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
        "error_codes": ("openjiuwen_runtime_error", "openjiuwen_turn_error"),
    },
    "tool": {"prompt": "Please use the tool to add 4 and 5."},
    "tool_error": {"prompt": "Please use the tool explode now"},
    "approval": {"prompt": "Please use the tool to add 4 and 5."},
    "user_input": {
        "prompt": "Please use the tool to add 4 and 5.",
        "expected_text": "The answer is 9.",
    },
    "checkpoint_write": {"prompt": "Remember this codeword exactly: COBALT-42. Reply with OK only."},
    "checkpoint_read": {
        "prompt": "What was the codeword? Reply with the codeword only.",
        "expected_text": "Hello from fake!",
        "fresh_expected_text": "Hello from fake!",
    },
    "models": {
        "prompt": "hello before switch",
        "follow_up_prompt": "hello after switch",
        "model_ids": ("fake-model", "fake-model-2"),
        "default_model": "fake-model",
        "target_model": "fake-model-2",
        "supports_effort": True,
    },
}


def _ask_user_rail() -> Any:
    from openjiuwen.core.runner.callback import AbortError
    from openjiuwen.core.single_agent.interrupt import InterruptRequest, ToolInterruptException
    from openjiuwen.core.single_agent.rail.base import AgentRail

    question = "Favorite color?"
    owner = "harnessdeck.conformance.ask_user"

    class _AskUserRail(AgentRail):
        priority = 90

        async def before_tool_call(self, ctx: Any) -> None:
            call = getattr(ctx.inputs, "tool_call", None)
            if call is None:
                return
            answer = ctx.extra.get("_resume_interrupt_answers", {}).get(call.id, {}).get(owner)
            if answer is None:
                request = InterruptRequest(
                    message="Need input",
                    interrupt_kind="ask_user",
                    interrupt_owner=owner,
                    metadata={
                        "questions": [
                            {"header": "Color", "question": question, "options": []}
                        ]
                    },
                )
                raise AbortError(
                    reason="conformance ask-user interrupt",
                    cause=ToolInterruptException(request=request, tool_call=call),
                    is_error=False,
                )

    return _AskUserRail()


class _ConfiguredOpenJiuwenAdapter:
    """Bind one adapter config so ``create()`` needs no arguments."""

    info = OpenJiuwenAdapter.info

    def __init__(self, config: Mapping[str, Any]) -> None:
        self._config = dict(config)

    def create(self, config: Mapping[str, Any] | None = None) -> Any:
        merged = dict(self._config)
        if config is not None:
            merged.update(config)
        return OpenJiuwenAdapter().create(merged)


class OpenJiuwenConformanceProfile(ConformanceProfile):
    """Conformance profile backed by a real openJiuwen agent and fake model server."""

    harness_name = "openjiuwen"

    def __init__(self, server: FakeOpenAIServer) -> None:
        self._server = server

    def release_slow(self) -> None:
        self._server.state.release_slow.set()

    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        spec = dict(_PROMPTS[kind])
        config_overrides: dict[str, Any] = {}
        if kind == "approval":
            config_overrides["require_tool_approval"] = True
        elif kind == "user_input":
            config_overrides["rails"] = [_ask_user_rail()]
        elif kind == "models":
            config_overrides["models"] = [
                {"id": "fake-model", "efforts": ["low", "high"]},
                {"id": "fake-model-2", "efforts": ["low", "high"]},
            ]
        adapter = _ConfiguredOpenJiuwenAdapter(
            config_for(self._server, **config_overrides)
        )
        return ConformanceScenario(
            adapter=adapter,
            context=context_for(**context_overrides),
            **spec,
        )


__all__ = ["OpenJiuwenConformanceProfile"]
