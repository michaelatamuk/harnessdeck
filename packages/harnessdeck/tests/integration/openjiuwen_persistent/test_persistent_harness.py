"""Integration tests for the openJiuwen PersistentAgent adapter over a fake model server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    ApprovalRequest,
    ApprovalResponse,
    ConfigurationError,
    HarnessContext,
    HarnessInput,
    LifecyclePhase,
    ResumePolicy,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen_persistent import OpenJiuwenPersistentAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer


@pytest.fixture
def fake_openai():
    with FakeOpenAIServer() as server:
        yield server


def _config(server: FakeOpenAIServer, tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": server.base_url,
        "verify_ssl": False,
        "max_iterations": 4,
        "persistent_db_path": str(tmp_path / "persistent.db"),
    }
    config.update(overrides)
    return config


def _context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_id": "persistent-test-agent",
        "host_session_id": "persistent-test-host",
        "workspace": ".",
        "instructions": "You are a test agent for HarnessDeck PersistentAgent.",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def test_persistent_plain_turn_multi_turn_and_checkpoint_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    config = _config(fake_openai, tmp_path)
    first = OpenJiuwenPersistentAdapter().create(config)
    await first.start(_context())
    try:
        receipt = await first.send(HarnessInput("hello conformance"))
        events = await collect_turn(first, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.metadata["harness"] == "openjiuwen-persistent"
        assert terminal.result.usage.total_tokens == 8

        second = await first.send(HarnessInput("second question unique-pa"))
        second_events = await collect_turn(first, second.turn_id, timeout=20)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED
        assert len(fake_openai.state.requests) >= 2
        rendered = " ".join(
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "hello conformance" in rendered
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == first.native_session_id
        assert checkpoint.data["persistent_state_store"] == (
            "harnessdeck.openjiuwen.persistent.sqlite"
        )
        assert checkpoint.data["persistent_state_fingerprint"]
        session_id = first.native_session_id
    finally:
        await first.stop()

    resumed = OpenJiuwenPersistentAdapter().create(config)
    await resumed.start(
        _context(
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert resumed.native_session_id == session_id
        third = await resumed.send(HarnessInput("third question after restart"))
        third_events = await collect_turn(resumed, third.turn_id, timeout=20)
        assert terminal_of(third_events).phase is TurnPhase.FINISHED
        rendered = " ".join(
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "hello conformance" in rendered
        await resumed.delete_session()
        assert resumed.native_session_id != session_id
    finally:
        await resumed.stop()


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


async def test_persistent_tool_turn_emits_tool_lifecycle(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, tools=[_make_add_tool()])
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        phases = [tool.phase for tool in tools]
        assert LifecyclePhase.STARTED in phases or LifecyclePhase.COMPLETED in phases
        completed = next(tool for tool in tools if tool.phase is LifecyclePhase.COMPLETED)
        assert completed.name == "add"
        assert completed.result == "9" or completed.result == 9
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text is not None
        assert "9" in terminal.result.final_text
    finally:
        await harness.stop()


async def test_persistent_approval_pause_and_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="ok")

    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await harness.start(_context(approvals=approve))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        completed = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, ToolEvent)
            and envelope.payload.phase is LifecyclePhase.COMPLETED
        ]
        assert completed and completed[0].name == "add"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "9" in terminal.result.final_text
    finally:
        await harness.stop()


async def test_persistent_approval_denial_continues_without_tool(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    async def deny(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="no")

    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await harness.start(_context(approvals=deny))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert not any(tool.phase is LifecyclePhase.COMPLETED for tool in tools)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "denied" in terminal.result.final_text.lower()
    finally:
        await harness.stop()


async def test_persistent_allowed_tools_denies_unlisted_tool(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            allowed_tools=["other_tool"],
        )
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert not any(tool.phase is LifecyclePhase.COMPLETED for tool in tools)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "denied" in terminal.result.final_text.lower()
    finally:
        await harness.stop()


async def test_persistent_rejects_unsupported_tool_configuration(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, output_schema={"type": "object"})
    )
    with pytest.raises(ConfigurationError, match="does not support"):
        await harness.start(_context())
    await harness.stop()
