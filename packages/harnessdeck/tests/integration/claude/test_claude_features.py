from __future__ import annotations

import asyncio
from typing import Any

from harnessdeck import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    RawEvent,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.harnesses.claude import ClaudeAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.claude.helpers import add_tool, make_context
from tests.integration.fixtures.claude_fake import FakeClaudeState


async def test_portable_host_tool_lifecycle(fake_claude: FakeClaudeState) -> None:
    harness = ClaudeAdapter().create({"max_turns": 4})
    await harness.start(make_context(tools=(add_tool(),)))
    try:
        options = fake_claude.options[-1]
        assert "mcp__harnessdeck__add" in options.allowed_tools
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=10)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [event.payload for event in events if isinstance(event.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
        assert tools[0].name == "add"
        assert tools[0].arguments == {"a": 4, "b": 5}
        assert tools[1].result == 9
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "The answer is 9."
    finally:
        await harness.stop()


async def test_require_tool_approval_routes_normalized_tool_name(
    fake_claude: FakeClaudeState,
) -> None:
    from harnessdeck import ApprovalResponse

    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True)

    harness = ClaudeAdapter().create({"require_tool_approval": True})
    await harness.start(make_context(tools=(add_tool(),), approvals=approve))
    try:
        assert fake_claude.options[-1].allowed_tools == []
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=10)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        assert dict(seen[0].arguments) == {"a": 4, "b": 5}
    finally:
        await harness.stop()


async def test_structured_output_thinking_and_hooks(fake_claude: FakeClaudeState) -> None:
    hook_calls: list[Any] = []

    def hook(input_data: Any, tool_use_id: Any, context: Any) -> dict[str, Any]:
        hook_calls.append((input_data, tool_use_id, context))
        return {"continue": True}

    harness = ClaudeAdapter().create(
        {
            "output_format": {"type": "json_schema", "schema": {"type": "object"}},
            "hooks": {"PreToolUse": [hook]},
        }
    )
    await harness.start(make_context())
    try:
        structured = await harness.send(HarnessInput("return structured output"))
        result = (await collect_turn(harness, structured.turn_id, timeout=10))[-1].payload.result
        assert result is not None
        assert result.structured_output == {"answer": 42}

        thinking = await harness.send(HarnessInput("think about thinking"))
        events = await collect_turn(harness, thinking.turn_id, timeout=10)
        reasoning = [
            event.payload
            for event in events
            if isinstance(event.payload, OutputEvent)
            and event.payload.channel is OutputChannel.REASONING
        ]
        assert reasoning and "thinking hard" in "".join(str(item.content) for item in reasoning)

        hook_receipt = await harness.send(HarnessInput("run hook now"))
        hook_events = await collect_turn(harness, hook_receipt.turn_id, timeout=10)
        raw = [event.payload for event in hook_events if isinstance(event.payload, RawEvent)]
        assert any(
            item.harness == "claude"
            and item.name == "hook"
            and item.data.get("event") == "PreToolUse"
            for item in raw
        )
        assert len(hook_calls) == 1
    finally:
        await harness.stop()


async def test_force_abort_disconnects_and_reconnects(fake_claude: FakeClaudeState) -> None:
    harness = ClaudeAdapter().create({})
    await harness.start(make_context())
    try:
        old_session = harness.native_session_id
        receipt = await harness.send(HarnessInput("slow working request"))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=10))
        await asyncio.sleep(0.05)
        await harness.abort(mode=AbortMode.FORCE)
        events = await asyncio.wait_for(collecting, timeout=10)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE

        follow_up = await harness.send(HarnessInput("hello after force abort"))
        terminal = terminal_of(await collect_turn(harness, follow_up.turn_id, timeout=10))
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "Hello from fake!"
        reconnect = fake_claude.options[-1]
        assert old_session is not None
        assert reconnect.resume == old_session
        assert reconnect.session_id is None
        assert harness.native_session_id == old_session
    finally:
        await harness.stop()


async def test_immediate_graceful_abort_does_not_run_prompt(
    fake_claude: FakeClaudeState,
) -> None:
    harness = ClaudeAdapter().create({})
    await harness.start(make_context())
    try:
        before = len(fake_claude.prompts)
        receipt = await harness.send(HarnessInput("slow working request"))
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await collect_turn(harness, receipt.turn_id, timeout=10)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
        assert len(fake_claude.prompts) == before
        recovery = await harness.send(HarnessInput("hello after immediate abort"))
        terminal = terminal_of(await collect_turn(harness, recovery.turn_id, timeout=10))
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_immediate_force_abort_and_recovery(fake_claude: FakeClaudeState) -> None:
    harness = ClaudeAdapter().create({})
    await harness.start(make_context())
    try:
        old_session = harness.native_session_id
        receipt = await harness.send(HarnessInput("slow working request"))
        await harness.abort(mode=AbortMode.FORCE)
        events = await collect_turn(harness, receipt.turn_id, timeout=10)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
        recovery = await harness.send(HarnessInput("hello after immediate force abort"))
        terminal = terminal_of(await collect_turn(harness, recovery.turn_id, timeout=10))
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "Hello from fake!"
        assert fake_claude.options[-1].resume == old_session
        assert harness.native_session_id == old_session
    finally:
        await harness.stop()


def test_missing_conversation_error_is_session_unavailable() -> None:
    from harnessdeck.harnesses.claude.streaming.error_classifier import (
        classify_claude_exception,
    )

    class FakeConnectionError(Exception):
        pass

    error = classify_claude_exception(
        FakeConnectionError("No conversation found for session abc123"),
        {"CLIConnectionError": FakeConnectionError},
    )
    assert error.code == "claude_session_unavailable"
    assert error.category == "checkpoint"


async def test_result_errors_are_classified(fake_claude: FakeClaudeState) -> None:
    harness = ClaudeAdapter().create({})
    await harness.start(make_context())
    try:
        cases = [
            ("budget exceeded", "claude_budget_exceeded", "budget", False),
            ("auth-401 problem", "claude_auth_error", "authentication", False),
            ("rate-429 limit", "claude_rate_limited", "rate_limit", True),
            ("please-fail now", "claude_provider_unavailable", "provider", True),
        ]
        for prompt, code, category, retryable in cases:
            receipt = await harness.send(HarnessInput(prompt))
            terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=10))
            assert terminal.phase is TurnPhase.FAILED
            assert terminal.result is not None and terminal.result.error is not None
            assert terminal.result.error.code == code
            assert terminal.result.error.category == category
            assert terminal.result.error.retryable is retryable
    finally:
        await harness.stop()
