"""Opt-in live tests for the openJiuwen harness adapter.

They run only when real model configuration is supplied through:

    OPENJIUWEN_MODEL_NAME
    OPENJIUWEN_API_KEY
    OPENJIUWEN_API_BASE

and are skipped otherwise. No credentials are stored in the repository.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    HarnessContext,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    ResumePolicy,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from tests.contract.helpers import (
    assert_turn_invariants,
    collect_turn,
    terminal_of,
)
from tests.integration.openjiuwen.test_openjiuwen_harness import _make_add_tool

_LIVE_API_KEY = os.getenv("OPENJIUWEN_API_KEY")
_LIVE_API_BASE = os.getenv("OPENJIUWEN_API_BASE")
_LIVE_MODEL = os.getenv("OPENJIUWEN_MODEL_NAME")

if not (_LIVE_API_KEY and _LIVE_API_BASE and _LIVE_MODEL):
    pytest.skip(
        "set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE to run live tests",
        allow_module_level=True,
    )

# openJiuwen caches process-global clients against the running event loop, so
# all live scenarios share one module-scoped loop.
pytestmark = pytest.mark.asyncio(loop_scope="module")

CONTRACT_TIMEOUT_S = 180.0


def _live_config(**overrides: Any) -> dict[str, Any]:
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


def _live_context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "openjiuwen-live-test",
        "workspace": ".",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def test_live_plain_turn(tmp_path: Path) -> None:
    harness = OpenJiuwenAdapter().create(
        _live_config(
            checkpoint_db_path=str(tmp_path / "live-checkpoints.db"),
            system_prompt="Follow the user's formatting constraints exactly. Do not add commentary.",
        )
    )
    await harness.start(_live_context())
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


async def test_live_tool_turn(tmp_path: Path) -> None:
    add_tool = _make_add_tool()
    harness = OpenJiuwenAdapter().create(
        _live_config(
            checkpoint_db_path=str(tmp_path / "live-checkpoints.db"),
            tools=[add_tool],
            system_prompt=(
                "You are a precise arithmetic assistant. You MUST call the provided add tool for "
                "every arithmetic question; never compute the sum yourself. When finished, reply "
                "with just the numeric result."
            ),
        )
    )
    await harness.start(_live_context())
    try:
        receipt = await harness.send(
            HarnessInput("Use the add tool to compute 17 + 25. Reply with just the number.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert terminal.result.final_text is not None
        assert "42" in terminal.result.final_text

        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert any(
            isinstance(tool, ToolEvent) and tool.name == "add" and tool.phase is LifecyclePhase.COMPLETED
            for tool in tools
        )
    finally:
        await harness.stop()


async def test_live_tool_approval_gate(tmp_path: Path) -> None:
    add_tool = _make_add_tool()
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="live test allow")

    harness = OpenJiuwenAdapter().create(
        _live_config(
            checkpoint_db_path=str(tmp_path / "live-checkpoints.db"),
            tools=[add_tool],
            require_tool_approval=True,
            system_prompt=(
                "You are a precise arithmetic assistant. You MUST call the provided add tool for "
                "every arithmetic question; never compute the sum yourself. When finished, reply "
                "with just the numeric result."
            ),
        )
    )
    await harness.start(_live_context(approvals=approve))
    try:
        receipt = await harness.send(
            HarnessInput("Use the add tool to compute 19 + 23. Reply with just the number.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "42" in terminal.result.final_text
        assert seen and seen[0].tool_name == "add"
        assert dict(seen[0].arguments) == {"a": 19, "b": 23}
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert any(
            isinstance(tool, ToolEvent)
            and tool.name == "add"
            and tool.phase is LifecyclePhase.COMPLETED
            for tool in tools
        )
    finally:
        await harness.stop()


async def test_live_follow_up_memory(tmp_path: Path) -> None:
    harness = OpenJiuwenAdapter().create(
        _live_config(
            checkpoint_db_path=str(tmp_path / "live-checkpoints.db"),
            system_prompt=(
                "You are a memory test assistant. Remember codewords the user gives you and repeat "
                "them exactly when asked."
            )
        )
    )
    await harness.start(_live_context())
    try:
        first = await harness.send(HarnessInput("The codeword is COBALT-731. Reply with OK only."))
        first_events = await collect_turn(harness, first.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert terminal_of(first_events).phase is TurnPhase.FINISHED

        second = await harness.send(
            HarnessInput("What is the codeword? Reply with the codeword only.")
        )
        second_events = await collect_turn(harness, second.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(second_events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert terminal.result.final_text is not None
        assert "COBALT-731" in terminal.result.final_text
    finally:
        await harness.stop()


async def test_live_abort_active_turn(tmp_path: Path) -> None:
    harness = OpenJiuwenAdapter().create(
        _live_config(
            checkpoint_db_path=str(tmp_path / "live-checkpoints.db"),
            system_prompt=(
                "When asked to count, write the numbers one per line with no extra commentary."
            )
        )
    )
    await harness.start(_live_context())
    try:
        receipt = await harness.send(
            HarnessInput("Count slowly from 1 to 200, one number per line.")
        )
        first_chunk = asyncio.Event()

        async def _collect() -> list[Any]:
            seen: list[Any] = []
            async for envelope in harness.turn_events(receipt.turn_id):
                seen.append(envelope)
                payload = envelope.payload
                if (
                    isinstance(payload, OutputEvent)
                    and payload.channel is OutputChannel.ANSWER
                    and payload.operation is OutputOperation.DELTA
                ):
                    first_chunk.set()
            return seen

        collecting = asyncio.create_task(_collect())
        await asyncio.wait_for(first_chunk.wait(), timeout=CONTRACT_TIMEOUT_S)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.ABORTED, terminal.result
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_live_checkpoint_resume_across_harness_cycles(tmp_path: Path) -> None:
    db_path = str(tmp_path / "live-checkpoint-resume.db")
    system_prompt = (
        "You are a memory test assistant. Remember codewords exactly and repeat them when asked."
    )
    first = OpenJiuwenAdapter().create(
        _live_config(checkpoint_db_path=db_path, system_prompt=system_prompt)
    )
    context = HarnessContext(
        agent_id="live-ckpt-agent",
        host_session_id="live-ckpt-host",
        workspace=".",
        instructions=system_prompt,
    )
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

    # New adapter instance configured with the same explicit DB path restores
    # the conversation from disk; checkpoint data never selects a store path.
    second = OpenJiuwenAdapter().create(
        _live_config(system_prompt=system_prompt, checkpoint_db_path=db_path)
    )
    await second.start(
        HarnessContext(
            agent_id="live-ckpt-agent",
            host_session_id="live-ckpt-host",
            workspace=".",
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
        assert terminal.result is not None
        assert terminal.result.final_text is not None
        assert "SILVER-482" in terminal.result.final_text
    finally:
        await second.stop()
