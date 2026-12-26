"""Structured-output tests for the openJiuwen adapter over the fake model server."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck import (
    Capability,
    ConfigurationError,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from harnessdeck.testing import collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for, make_add_tool

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "integer"}},
    "required": ["answer"],
    "additionalProperties": False,
}


@pytest.fixture
def fake_openai(tmp_path: Path):
    with FakeOpenAIServer() as server:
        server.checkpoint_db = str(tmp_path / "checkpoints.db")
        yield server


async def test_structured_output_is_captured_and_round_finishes(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, output_schema=SCHEMA))
    assert harness.info.supports(Capability.STRUCTURED_OUTPUT)
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("structured answer please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        result = terminal.result
        assert result is not None
        assert result.structured_output == {"answer": 42}
        assert json.loads(result.final_text or "") == {"answer": 42}
        assert result.finish_reason == "force_finish"
        assert len(fake_openai.state.requests) == 1

        request = fake_openai.state.requests[0]
        tools = [
            tool["function"]
            for tool in request.get("tools", [])
            if tool.get("function", {}).get("name") == "structured_output"
        ]
        assert len(tools) == 1
        assert tools[0]["parameters"] == SCHEMA
        assert "[STRUCTURED OUTPUT]" in str(request["messages"][-1]["content"])

        tool_events = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, ToolEvent)
        ]
        assert any(
            event.name == "structured_output" and event.phase is LifecyclePhase.COMPLETED
            for event in tool_events
        )
    finally:
        await harness.stop()


async def test_missing_structured_submission_fails_the_turn(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, output_schema=SCHEMA))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("please answer normally, no-structured-please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        result = terminal.result
        assert result is not None
        assert result.error is not None
        assert result.error.code == "openjiuwen_structured_output_missing"
        assert result.error.category == "harness"
        assert result.error.retryable is False
        assert result.structured_output is None
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_invalid_structured_arguments_are_retried(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, output_schema=SCHEMA))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("structured-retry please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        result = terminal.result
        assert result is not None
        assert result.structured_output == {"answer": 42}
        assert len(fake_openai.state.requests) == 2
    finally:
        await harness.stop()


async def test_structured_tool_bypasses_host_approval_and_allowlist(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(
            fake_openai,
            output_schema=SCHEMA,
            require_tool_approval=True,
            allowed_tools=[],
        )
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("structured answer please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.structured_output == {"answer": 42}
    finally:
        await harness.stop()


async def test_structured_output_reserves_the_tool_name(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(
            fake_openai,
            output_schema=SCHEMA,
            tools=[make_add_tool("structured_output")],
        )
    )
    with pytest.raises(ConfigurationError, match="duplicate openjiuwen tool name"):
        await harness.start(context_for())
