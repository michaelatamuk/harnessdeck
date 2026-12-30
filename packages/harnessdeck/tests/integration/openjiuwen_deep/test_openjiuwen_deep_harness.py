"""Integration tests for the openJiuwen DeepAgent adapter over a fake model server."""

from __future__ import annotations

import asyncio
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
from harnessdeck.harnesses.openjiuwen_deep import OpenJiuwenDeepAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer


@pytest.fixture
def fake_openai(tmp_path: Path):
    with FakeOpenAIServer() as server:
        server.checkpoint_db = str(tmp_path / "checkpoints.db")
        yield server


def _config(server: FakeOpenAIServer, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": server.base_url,
        "verify_ssl": False,
        "max_iterations": 4,
        "checkpoint_db_path": server.checkpoint_db,
    }
    config.update(overrides)
    return config


def _context(tmp_path: Path, **overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "openjiuwen-deep-test",
        "workspace": str(tmp_path),
        "instructions": "You are a test agent for HarnessDeck.",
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
            "properties": {
                "a": {"type": "number"},
                "b": {"type": "number"},
            },
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


async def test_deep_plain_turn_and_tool_turn(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenDeepAdapter().create(_config(fake_openai))
    await harness.start(_context(tmp_path))
    try:
        receipt = await harness.send(HarnessInput("hello conformance"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.metadata["harness"] == "openjiuwen-deep"
    finally:
        await harness.stop()

    tool_harness = OpenJiuwenDeepAdapter().create(
        _config(fake_openai, tools=[_make_add_tool()])
    )
    await tool_harness.start(_context(tmp_path))
    try:
        receipt = await tool_harness.send(
            HarnessInput("Please use the tool to add 1 and 2.")
        )
        events = await collect_turn(tool_harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        phases = [tool.phase for tool in tools]
        assert LifecyclePhase.STARTED in phases
        assert LifecyclePhase.COMPLETED in phases
        completed = next(tool for tool in tools if tool.phase is LifecyclePhase.COMPLETED)
        assert completed.name == "add"
        assert completed.result == 3
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The answer is 3."
    finally:
        await tool_harness.stop()


async def test_deep_approval_and_abort(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="ok")

    harness = OpenJiuwenDeepAdapter().create(
        _config(fake_openai, tools=[_make_add_tool()], require_tool_approval=True)
    )
    await harness.start(_context(tmp_path, approvals=approve))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        assert terminal_of(events).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()

    abort_harness = OpenJiuwenDeepAdapter().create(_config(fake_openai))
    await abort_harness.start(_context(tmp_path))
    try:
        fake_openai.state.release_slow.clear()
        receipt = await abort_harness.send(HarnessInput("slow working request"))
        first_chunk = asyncio.Event()

        async def _collect() -> list[Any]:
            chunks: list[Any] = []
            async for envelope in abort_harness.turn_events(receipt.turn_id):
                chunks.append(envelope)
                payload = envelope.payload
                if (
                    isinstance(payload, OutputEvent)
                    and payload.channel is OutputChannel.ANSWER
                    and payload.operation is OutputOperation.DELTA
                ):
                    first_chunk.set()
            return chunks

        collecting_abort = asyncio.create_task(_collect())
        await asyncio.wait_for(first_chunk.wait(), timeout=20)
        await abort_harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting_abort, timeout=20)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert abort_harness.state is HarnessState.IDLE
    finally:
        fake_openai.state.release_slow.set()
        await abort_harness.stop()


async def test_deep_checkpoint_resume_and_delete_session(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    config = _config(fake_openai)
    first = OpenJiuwenDeepAdapter().create(config)
    context = _context(
        tmp_path,
        agent_id="deep-ckpt-agent",
        host_session_id="deep-ckpt-host",
    )
    await first.start(context)
    try:
        receipt = await first.send(HarnessInput("Remember this codeword exactly: COBALT-42."))
        assert terminal_of(await collect_turn(first, receipt.turn_id, timeout=20)).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == first.native_session_id
        second = await first.send(HarnessInput("What was the codeword?"))
        assert terminal_of(await collect_turn(first, second.turn_id, timeout=20)).phase is TurnPhase.FINISHED
    finally:
        await first.stop()

    resumed = OpenJiuwenDeepAdapter().create(config)
    await resumed.start(
        _context(
            tmp_path,
            agent_id="deep-ckpt-agent",
            host_session_id="deep-ckpt-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        receipt = await resumed.send(HarnessInput("What was the codeword?"))
        events = await collect_turn(resumed, receipt.turn_id, timeout=20)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        await resumed.delete_session()
        assert resumed.native_session_id != checkpoint.native_session_id
    finally:
        await resumed.stop()
