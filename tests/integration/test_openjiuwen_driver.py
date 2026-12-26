"""Integration tests for the openJiuwen driver.

They run a real openJiuwen ReActAgent against a local OpenAI-compatible fake
server, so no external credentials or network access are needed. The whole
module is skipped when the optional ``openjiuwen`` package is not installed.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    AbortMode,
    HarnessContext,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    ToolEvent,
    TurnPhase,
    UsageEvent,
)
from harnessdeck.drivers.openjiuwen import OpenJiuwenProvider
from tests.contract.helpers import (
    assert_turn_invariants,
    collect_turn,
    terminal_of,
)
from tests.integration.fake_openai import FakeOpenAIServer


@pytest.fixture
def fake_openai():
    with FakeOpenAIServer() as server:
        yield server


def _config(server: FakeOpenAIServer, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": server.base_url,
        "verify_ssl": False,
        "max_iterations": 4,
    }
    config.update(overrides)
    return config


def _context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "openjiuwen-test",
        "workspace": ".",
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
                "a": {"type": "number", "description": "First addend"},
                "b": {"type": "number", "description": "Second addend"},
            },
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


async def test_plain_turn_streams_through_real_openjiuwen_agent(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenProvider().create(_config(fake_openai))
    await harness.start(_context())
    try:
        assert harness.native_session_id is not None
        assert harness.native_session_id.startswith("harnessdeck-")
        assert harness.state is HarnessState.IDLE

        receipt = await harness.send(HarnessInput("hello openjiuwen"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)

        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.usage.total_tokens == 8
        assert terminal.result.metadata["driver"] == "openjiuwen"
        assert terminal.result.metadata["model"] == "fake-model"

        deltas = [
            envelope.payload.content
            for envelope in events
            if isinstance(envelope.payload, OutputEvent)
            and envelope.payload.channel is OutputChannel.ANSWER
            and envelope.payload.operation is OutputOperation.DELTA
        ]
        assert "".join(str(part) for part in deltas) == "Hello from fake!"
        finals = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, OutputEvent)
            and envelope.payload.operation is OutputOperation.FINAL
        ]
        assert finals and finals[0].content == "Hello from fake!"
        assert any(isinstance(envelope.payload, UsageEvent) for envelope in events)
        assert harness.state is HarnessState.IDLE

        first_request = fake_openai.state.requests[0]
        system_message = first_request["messages"][0]
        assert system_message["role"] == "system"
        assert "test agent for HarnessDeck" in str(system_message["content"])
    finally:
        await harness.stop()


async def test_tool_turn_emits_tool_lifecycle(fake_openai: FakeOpenAIServer) -> None:
    add_tool = _make_add_tool()
    harness = OpenJiuwenProvider().create(_config(fake_openai, tools=[add_tool]))
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)

        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        phases = [tool.phase for tool in tools]
        assert LifecyclePhase.STARTED in phases
        assert LifecyclePhase.COMPLETED in phases
        started = next(tool for tool in tools if tool.phase is LifecyclePhase.STARTED)
        completed = next(tool for tool in tools if tool.phase is LifecyclePhase.COMPLETED)
        assert started.tool_call_id == completed.tool_call_id
        assert started.name == "add"
        assert started.arguments == {"a": 1, "b": 2}
        assert completed.result == 3

        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The answer is 3."

        assert len(fake_openai.state.requests) >= 2
        last_request = fake_openai.state.requests[-1]
        assert any(message.get("role") == "tool" for message in last_request["messages"])
    finally:
        await harness.stop()


async def test_follow_up_turn_reuses_conversation_context(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenProvider().create(_config(fake_openai))
    await harness.start(_context())
    try:
        first = await harness.send(HarnessInput("first question unique-alpha"))
        first_events = await collect_turn(harness, first.turn_id, timeout=20)
        assert terminal_of(first_events).phase is TurnPhase.FINISHED

        second = await harness.send(HarnessInput("second question"))
        second_events = await collect_turn(harness, second.turn_id, timeout=20)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED

        requests = fake_openai.state.requests
        assert len(requests) == 2
        first_messages = requests[0]["messages"]
        second_messages = requests[1]["messages"]
        assert len(second_messages) > len(first_messages)
        rendered = " ".join(str(message.get("content", "")) for message in second_messages)
        assert "unique-alpha" in rendered
    finally:
        await harness.stop()


async def test_abort_cancels_active_turn(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenProvider().create(_config(fake_openai))
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("slow working request"))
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
        await asyncio.wait_for(first_chunk.wait(), timeout=20)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.ABORTED
        assert terminal.result is not None
        assert harness.state is HarnessState.IDLE
    finally:
        fake_openai.state.release_slow.set()
        await harness.stop()


async def test_provider_error_becomes_failed_turn(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenProvider().create(_config(fake_openai, max_iterations=1))
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("please-fail now"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code in {"openjiuwen_runtime_error", "openjiuwen_turn_error"}
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()
