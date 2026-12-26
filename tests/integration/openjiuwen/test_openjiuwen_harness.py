"""Integration tests for the openJiuwen harness adapter.

They run a real openJiuwen ReActAgent against a local OpenAI-compatible fake
server, so no external credentials or network access are needed. The whole
module is skipped when the optional ``openjiuwen`` package is not installed.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    AbortMode,
    CheckpointError,
    DeliveryMode,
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
    UsageEvent,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from tests.contract.helpers import (
    assert_turn_invariants,
    collect_turn,
    terminal_of,
)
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
    harness = OpenJiuwenAdapter().create(_config(fake_openai))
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
        assert terminal.result.metadata["harness"] == "openjiuwen"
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
    harness = OpenJiuwenAdapter().create(_config(fake_openai, tools=[add_tool]))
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
    harness = OpenJiuwenAdapter().create(_config(fake_openai))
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


async def test_mcp_stdio_server_tool_turn(fake_openai: FakeOpenAIServer) -> None:
    fixture_script = Path(__file__).resolve().parent.parent / "fixtures" / "mcp_fixture_server.py"
    mcp_server = {
        "name": "fixture",
        "transport": "stdio",
        "command": [sys.executable, str(fixture_script)],
        "cwd": str(fixture_script.parent),
        "timeout_s": 30,
    }
    harness = OpenJiuwenAdapter().create(
        _config(fake_openai, mcp_servers=[mcp_server], max_iterations=5)
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(
            HarnessInput("Use the mcp fixture tool to add 10 and 20. Reply with just the number.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)

        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        add_tools = [tool for tool in tools if "add" in tool.name.lower()]
        assert any(tool.phase is LifecyclePhase.STARTED for tool in add_tools)
        assert any(tool.phase is LifecyclePhase.COMPLETED for tool in add_tools)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert terminal.result.final_text == "MCP answer is 30."
    finally:
        await harness.stop()


async def test_steer_injects_message_into_active_turn(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(_config(fake_openai))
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
        steer_receipt = await harness.send(
            HarnessInput("STEER-TARGET focus on tests"), mode=DeliveryMode.STEER
        )
        assert steer_receipt.accepted_mode is DeliveryMode.STEER
        assert steer_receipt.turn_id == receipt.turn_id

        # Let the blocked model response finish; openJiuwen should then drain
        # the steering queue and make one more model call.
        fake_openai.state.release_slow.set()
        events = await asyncio.wait_for(collecting, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Steered answer."
        assert len(fake_openai.state.requests) >= 2
        rendered = " ".join(
            str(message.get("content", "")) for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "STEER-TARGET" in rendered
    finally:
        fake_openai.state.release_slow.set()
        await harness.stop()


async def test_abort_cancels_active_turn(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(_config(fake_openai))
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


async def test_harness_error_becomes_failed_turn(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(_config(fake_openai, max_iterations=1))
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


async def test_checkpoint_resume_with_new_adapter_instance(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    config = _config(fake_openai)
    first = OpenJiuwenAdapter().create(config)
    first_context = HarnessContext(
        agent_id="agent-ckpt",
        host_session_id="host-ckpt",
        workspace=".",
        instructions="Remember user details.",
    )
    await first.start(first_context)
    try:
        receipt = await first.send(HarnessInput("first secret token unique-ckpt-987"))
        assert terminal_of(await collect_turn(first, receipt.turn_id, timeout=20)).phase is TurnPhase.FINISHED
        native_id = first.native_session_id
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == native_id
        assert checkpoint.sequence >= 2
        assert checkpoint.data["checkpoint_store"] == "openjiuwen.persistence.sqlite"
        assert checkpoint.data["checkpoint_store_fingerprint"]
        assert checkpoint.data["model"] == "fake-model"
        assert "checkpoint_db_path" not in checkpoint.data
        assert config["checkpoint_db_path"] not in repr(checkpoint.data)
    finally:
        await first.stop()

    # Checkpoints never select a store path. Without an explicit
    # checkpoint_db_path the adapter refuses non-default stores instead of
    # opening an arbitrary absolute path from checkpoint data.
    second_config = {key: value for key, value in config.items() if key != "checkpoint_db_path"}
    unconfigured = OpenJiuwenAdapter().create(second_config)
    with pytest.raises(CheckpointError, match="configure checkpoint_db_path"):
        await unconfigured.start(
            HarnessContext(
                agent_id="agent-ckpt",
                host_session_id="host-ckpt",
                workspace=".",
                instructions="Remember user details.",
                checkpoint=checkpoint,
                resume_policy=ResumePolicy.REQUIRE,
            )
        )
    assert unconfigured.state.value == "new"

    # A configured store restores the conversation and keeps the native session.
    second = OpenJiuwenAdapter().create(config)
    second_context = HarnessContext(
        agent_id="agent-ckpt",
        host_session_id="host-ckpt",
        workspace=".",
        instructions="Remember user details.",
        checkpoint=checkpoint,
        resume_policy=ResumePolicy.REQUIRE,
    )
    await second.start(second_context)
    try:
        assert second.native_session_id == native_id
        receipt = await second.send(HarnessInput("second question"))
        second_events = await collect_turn(second, receipt.turn_id, timeout=20)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED
        request = fake_openai.state.requests[-1]
        rendered = " ".join(str(message.get("content", "")) for message in request["messages"])
        assert "unique-ckpt-987" in rendered
    finally:
        await second.stop()

    # An explicitly different checkpoint store must be rejected, not silently
    # started as an empty conversation.
    other_db = str(tmp_path / "other-checkpoints.db")
    wrong_store = OpenJiuwenAdapter().create({**config, "checkpoint_db_path": other_db})
    with pytest.raises(CheckpointError, match="different checkpoint_db_path"):
        await wrong_store.start(
            HarnessContext(
                agent_id="agent-ckpt",
                host_session_id="host-ckpt",
                checkpoint=checkpoint,
                resume_policy=ResumePolicy.REQUIRE,
            )
        )

    # REQUIRE without a checkpoint fails before startup.
    with pytest.raises(CheckpointError, match="needs a checkpoint"):
        await OpenJiuwenAdapter().create(config).start(
            HarnessContext(
                agent_id="agent-ckpt",
                host_session_id="host-ckpt",
                resume_policy=ResumePolicy.REQUIRE,
            )
        )


async def test_abort_and_follow_up_keep_durable_checkpoint(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(_config(fake_openai))
    await harness.start(_context(agent_id="agent-abort-ckpt", host_session_id="host-abort-ckpt"))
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
        aborted_events = await asyncio.wait_for(collecting, timeout=20)
        assert terminal_of(aborted_events).phase is TurnPhase.ABORTED
        fake_openai.state.release_slow.set()

        # The same harness cycle can continue after an aborted turn.
        follow_up = await harness.send(HarnessInput("after abort"))
        follow_terminal = terminal_of(await collect_turn(harness, follow_up.turn_id, timeout=20))
        assert follow_terminal.phase is TurnPhase.FINISHED, follow_terminal.result
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
    finally:
        fake_openai.state.release_slow.set()
        await harness.stop()
