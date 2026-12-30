"""Opt-in live tests for the openJiuwen DeepAgent adapter.

They run only when OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and
OPENJIUWEN_API_BASE are supplied. No credentials are stored in the repository.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    HarnessContext,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    ResumePolicy,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen_deep import OpenJiuwenDeepAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of

_LIVE_API_KEY = os.getenv("OPENJIUWEN_API_KEY")
_LIVE_API_BASE = os.getenv("OPENJIUWEN_API_BASE")
_LIVE_MODEL = os.getenv("OPENJIUWEN_MODEL_NAME")

if not (_LIVE_API_KEY and _LIVE_API_BASE and _LIVE_MODEL):
    pytest.skip(
        "set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE to run live tests",
        allow_module_level=True,
    )

pytestmark = pytest.mark.asyncio(loop_scope="module")
CONTRACT_TIMEOUT_S = 180.0


def _live_config(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": _LIVE_MODEL,
        "model_provider": os.getenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI"),
        "api_key": _LIVE_API_KEY,
        "api_base": _LIVE_API_BASE,
        "verify_ssl": True,
        "max_iterations": 5,
    }
    config.update(overrides)
    return config


def _live_context(tmp_path: Path, **overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_id": "openjiuwen-deep-live",
        "host_session_id": "openjiuwen-deep-live-host",
        "agent_name": "openjiuwen-deep-live-test",
        "workspace": str(tmp_path),
    }
    values.update(overrides)
    return HarnessContext(**values)


def _make_add_tool() -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="add",
        description="Add two numbers and return their sum.",
        input_params={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


async def test_deep_live_plain_turn(tmp_path: Path) -> None:
    harness = OpenJiuwenDeepAdapter().create(
        _live_config(
            tmp_path,
            system_prompt="Follow the user's formatting constraints exactly. Do not add commentary.",
        )
    )
    await harness.start(_live_context(tmp_path))
    try:
        receipt = await harness.send(
            HarnessInput("Reply with exactly the single word PONG and nothing else.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert terminal.result.final_text is not None
        assert "PONG" in terminal.result.final_text.upper()
        assert terminal.result.usage.total_tokens > 0
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_deep_live_tool_turn(tmp_path: Path) -> None:
    harness = OpenJiuwenDeepAdapter().create(
        _live_config(
            tmp_path,
            tools=[_make_add_tool()],
            system_prompt=(
                "You are a precise arithmetic assistant. You MUST call the provided add tool for "
                "every arithmetic question; never compute the sum yourself. When finished, reply "
                "with just the numeric result."
            ),
        )
    )
    await harness.start(_live_context(tmp_path))
    try:
        receipt = await harness.send(
            HarnessInput("Use the add tool to compute 17 + 25. Reply with just the number.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "42" in terminal.result.final_text
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert any(
            tool.name == "add" and tool.phase is LifecyclePhase.COMPLETED for tool in tools
        )
    finally:
        await harness.stop()


async def test_deep_live_checkpoint_resume(tmp_path: Path) -> None:
    system_prompt = (
        "You are a memory test assistant. Remember codewords exactly and repeat them when asked."
    )
    config = _live_config(tmp_path, system_prompt=system_prompt)
    first = OpenJiuwenDeepAdapter().create(config)
    context = _live_context(tmp_path, instructions=system_prompt)
    await first.start(context)
    try:
        receipt = await first.send(
            HarnessInput("Remember this codeword exactly: SILVER-482. Reply with OK only.")
        )
        first_events = await collect_turn(first, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert terminal_of(first_events).phase is TurnPhase.FINISHED, terminal_of(first_events).result
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
    finally:
        await first.stop()

    second = OpenJiuwenDeepAdapter().create(config)
    await second.start(
        _live_context(
            tmp_path,
            instructions=system_prompt,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        receipt = await second.send(
            HarnessInput("What was the codeword? Reply with the codeword only.")
        )
        second_events = await collect_turn(second, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(second_events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "SILVER-482" in terminal.result.final_text
    finally:
        await second.stop()
