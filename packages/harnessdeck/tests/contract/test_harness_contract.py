"""Reference conformance suite.

Every harness adapter is expected to pass these checks (using its own prompt profile for
tool/steer/approval scenarios). The suite runs here against the built-in mock
adapter so the contract itself is executable.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import pytest

from harnessdeck.core import (
    TERMINAL_TURN_PHASES,
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    Capability,
    CheckpointError,
    ConfigurationError,
    DeliveryMode,
    Harness,
    HarnessAdapter,
    HarnessContext,
    HarnessInput,
    HarnessState,
    HostTool,
    LifecyclePhase,
    ModelSelection,
    OutputEvent,
    ResumePolicy,
    StateError,
    ToolEvent,
    TurnLifecycle,
    TurnPhase,
    UsageEvent,
    UserInputRequest,
    UserInputResponse,
)
from harnessdeck.testing import (
    answer_deltas,
    assert_turn_invariants,
    collect_turn,
    final_outputs,
    terminal_of,
)


def _context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "workspace": ".",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def _wait_for_running(harness: Harness) -> None:
    for _ in range(400):
        if harness.state is HarnessState.RUNNING:
            return
        await asyncio.sleep(0.005)
    raise AssertionError("harness did not enter RUNNING")


async def test_adapter_and_harness_satisfy_protocols(adapter) -> None:
    assert isinstance(adapter, HarnessAdapter)
    harness = adapter.create()
    assert isinstance(harness, Harness)
    assert harness.info.name == "mock"
    assert harness.state is HarnessState.NEW
    assert harness.native_session_id is None
    assert await harness.export_checkpoint() is None
    assert await harness.thread_metadata() is None


async def test_start_stop_is_idempotent_and_ends_the_stream(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context(agent_id="agent-lifecycle", host_session_id="session-lifecycle"))
    assert harness.state is HarnessState.IDLE
    assert harness.native_session_id

    with pytest.raises(StateError):
        await harness.start(_context())

    await harness.stop()
    await harness.stop()
    assert harness.state is HarnessState.STOPPED

    events = [envelope async for envelope in harness.events()]
    assert events, "start/stop should produce observable state changes"
    assert events[0].payload.current is HarnessState.IDLE
    assert events[-1].payload.current is HarnessState.STOPPED
    assert events[-1].sequence > events[0].sequence

    # A finished stream stays finished and no new work can be accepted.
    assert [envelope async for envelope in harness.events()] == []
    with pytest.raises(StateError):
        await harness.send(HarnessInput("too late"))


async def test_stop_before_start_is_a_clean_terminal_cycle(adapter) -> None:
    harness = adapter.create()
    await harness.stop()
    await harness.stop()
    assert harness.state is HarnessState.STOPPED
    events = [envelope async for envelope in harness.events()]
    assert len(events) == 1
    assert events[0].payload.previous is HarnessState.NEW
    assert events[0].payload.current is HarnessState.STOPPED
    with pytest.raises(StateError):
        await harness.start(_context())


async def test_concurrent_stop_is_serialized(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("slow 0.02 500"))
    await asyncio.gather(harness.stop(), harness.stop(), harness.stop())
    assert harness.state is HarnessState.STOPPED

    events = [envelope async for envelope in harness.events()]
    terminal_events = [
        envelope.payload
        for envelope in events
        if isinstance(envelope.payload, TurnLifecycle)
        and envelope.payload.phase in TERMINAL_TURN_PHASES
    ]
    assert len(terminal_events) == 1
    assert [envelope.turn_id for envelope in events if isinstance(envelope.payload, TurnLifecycle)][:2] == [
        receipt.turn_id,
        receipt.turn_id,
    ]
    stopped_events = [
        event for event in events if getattr(event.payload, "current", None) is HarnessState.STOPPED
    ]
    assert len(stopped_events) == 1


async def test_text_turn_streams_and_completes(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("hello harness"))
    assert receipt.accepted_mode is DeliveryMode.AUTO

    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None
    result = terminal.result
    assert result.final_text == "Echo: hello harness"
    assert result.finish_reason == "end_turn"
    assert result.usage.total_tokens > 0

    deltas = answer_deltas(events)
    assert deltas, "expected streamed answer deltas"
    assert "".join(deltas) == result.final_text
    finals = final_outputs(events)
    assert finals and finals[0].content == result.final_text
    assert any(isinstance(envelope.payload, UsageEvent) for envelope in events)
    assert harness.state is HarnessState.IDLE
    await harness.stop()


async def test_follow_up_turns_share_one_stream_without_interleaving(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    cursor = harness.events()
    first = await harness.send(HarnessInput("first"))
    second = await harness.send(HarnessInput("second"))
    assert first.accepted_mode is DeliveryMode.AUTO
    assert second.accepted_mode is DeliveryMode.FOLLOW_UP
    assert first.turn_id != second.turn_id

    async def _collect_both() -> list[Any]:
        seen: list[Any] = []
        terminal_turns: set[str] = set()
        async for envelope in cursor:
            seen.append(envelope)
            payload = envelope.payload
            if isinstance(payload, TurnLifecycle) and payload.phase in TERMINAL_TURN_PHASES:
                if envelope.turn_id is not None:
                    terminal_turns.add(envelope.turn_id)
                if terminal_turns == {first.turn_id, second.turn_id}:
                    break
        return seen

    events = await asyncio.wait_for(_collect_both(), timeout=5)
    await cursor.aclose()

    by_turn: dict[str, list[Any]] = {}
    for envelope in events:
        if envelope.turn_id in {first.turn_id, second.turn_id}:
            by_turn.setdefault(envelope.turn_id, []).append(envelope)

    for turn_id, marker in ((first.turn_id, "Echo: first"), (second.turn_id, "Echo: second")):
        turn_events = by_turn[turn_id]
        assert_turn_invariants(turn_events, turn_id)
        terminal = terminal_of(turn_events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == marker

    first_end = max(envelope.sequence for envelope in by_turn[first.turn_id])
    second_start = min(envelope.sequence for envelope in by_turn[second.turn_id])
    assert first_end < second_start, "follow-up turn interleaved with the first turn"
    assert harness.state is HarnessState.IDLE
    await harness.stop()


async def test_event_stream_has_a_single_consumer_lease(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("slow 0.005 500"))
    stream = harness.events()
    await anext(stream)  # hold the single observation lease
    try:
        second = harness.turn_events(receipt.turn_id)
        with pytest.raises(StateError):
            await anext(second)
    finally:
        await stream.aclose()

    # Releasing the first cursor allows the remaining events to be consumed.
    await harness.stop()
    rest = [envelope async for envelope in harness.events()]
    assert rest and rest[-1].payload.current is HarnessState.STOPPED


async def test_steer_is_applied_to_the_active_turn(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    first = await harness.send(HarnessInput("slow 0.01 40"))
    steer = await harness.send(HarnessInput("focus on tests"), mode=DeliveryMode.STEER)
    assert steer.accepted_mode is DeliveryMode.STEER
    assert steer.turn_id == first.turn_id

    events = await collect_turn(harness, first.turn_id)
    assert_turn_invariants(events, first.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None
    assert "Steered: focus on tests" in (terminal.result.final_text or "")
    assert "".join(answer_deltas(events)).endswith(terminal.result.final_text or "")
    await harness.stop()


async def test_abort_active_turn_then_continue(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("slow 0.02 500"))
    collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id))
    await asyncio.sleep(0.03)
    await harness.abort(mode=AbortMode.GRACEFUL)

    events = await collecting
    assert_turn_invariants(events, receipt.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.ABORTED
    assert terminal.result is not None and terminal.result.status.value == "aborted"
    assert harness.state is HarnessState.IDLE

    follow_up = await harness.send(HarnessInput("after abort"))
    after = await collect_turn(harness, follow_up.turn_id)
    assert terminal_of(after).phase is TurnPhase.FINISHED
    assert terminal_of(after).result is not None
    assert terminal_of(after).result.final_text == "Echo: after abort"  # type: ignore[union-attr]
    await harness.stop()


async def test_failed_turn_is_structured_and_session_recovers(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("fail deliberate"))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FAILED
    assert terminal.result is not None and terminal.result.error is not None
    assert terminal.result.error.code == "mock_failure"
    assert terminal.result.error.retryable is True
    assert "deliberate" in terminal.result.error.message
    assert harness.state is HarnessState.IDLE

    next_receipt = await harness.send(HarnessInput("still alive"))
    next_events = await collect_turn(harness, next_receipt.turn_id)
    assert terminal_of(next_events).phase is TurnPhase.FINISHED
    await harness.stop()


async def test_tool_turn_emits_matching_tool_lifecycle(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput('tool:echo {"value": 7}'))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)

    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
    assert tools[0].tool_call_id == tools[1].tool_call_id
    assert tools[0].name == "echo"
    assert tools[0].arguments == {"value": 7}
    assert tools[1].result == {"echo": {"value": 7}, "approved": True}
    terminal = terminal_of(events)
    assert terminal.result is not None
    assert terminal.result.final_text is not None
    assert terminal.result.final_text.startswith("Tool echo completed: ")
    await harness.stop()


async def test_approval_allow_path(adapter) -> None:
    seen: list[ApprovalRequest] = []

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="looks safe")

    harness = adapter.create()
    await harness.start(_context(approvals=handler))
    receipt = await harness.send(HarnessInput('tool:guarded {"approval": true, "value": 1}'))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    assert len(seen) == 1
    assert seen[0].tool_name == "guarded"
    assert seen[0].arguments == {"approval": True, "value": 1}

    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
    terminal = terminal_of(events)
    assert terminal.result is not None and terminal.result.final_text is not None
    assert "Tool guarded completed" in terminal.result.final_text
    await harness.stop()


async def test_approval_deny_path(adapter) -> None:
    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="not allowed")

    harness = adapter.create()
    await harness.start(_context(approvals=handler))
    receipt = await harness.send(HarnessInput('tool:guarded {"approval": true}'))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)

    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
    assert tools[1].error == "approval denied: not allowed"
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None and terminal.result.final_text is not None
    assert "Tool denied: guarded" in terminal.result.final_text
    await harness.stop()


async def test_approval_fails_closed_without_a_handler(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput('tool:guarded {"approval": true}'))
    events = await asyncio.wait_for(collect_turn(harness, receipt.turn_id), timeout=2)
    assert_turn_invariants(events, receipt.turn_id)

    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
    assert tools[1].error is not None and "no approval handler" in tools[1].error
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None and terminal.result.final_text is not None
    assert "Tool denied: guarded" in terminal.result.final_text
    await harness.stop()


async def test_checkpoint_resume_and_validation(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context(agent_id="agent-ckpt", host_session_id="session-ckpt"))
    native_id = harness.native_session_id
    receipt = await harness.send(HarnessInput("remember cobalt"))
    assert terminal_of(await collect_turn(harness, receipt.turn_id)).phase is TurnPhase.FINISHED
    checkpoint = await harness.export_checkpoint()
    assert checkpoint is not None
    assert checkpoint.harness == "mock"
    assert checkpoint.agent_id == "agent-ckpt"
    assert checkpoint.host_session_id == "session-ckpt"
    assert checkpoint.native_session_id == native_id
    assert checkpoint.sequence >= 2
    assert checkpoint.data["history_length"] >= 2
    await harness.stop()

    resumed = adapter.create()
    await resumed.start(
        _context(
            agent_id="agent-ckpt",
            host_session_id="session-ckpt",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    assert resumed.native_session_id == native_id
    recall = await resumed.send(HarnessInput("recall"))
    recall_events = await collect_turn(resumed, recall.turn_id)
    terminal = terminal_of(recall_events)
    assert terminal.result is not None and terminal.result.final_text == "Memory: cobalt"
    await resumed.stop()

    # Absent checkpoint with REQUIRE must fail instead of silently starting fresh.
    missing = adapter.create()
    with pytest.raises(CheckpointError):
        await missing.start(
            _context(
                agent_id="agent-ckpt",
                host_session_id="session-ckpt",
                resume_policy=ResumePolicy.REQUIRE,
            )
        )

    # Ownership is validated before a harness adapter may resume.
    wrong_harness = replace(checkpoint, harness="someone-else")
    wrong = adapter.create()
    with pytest.raises(CheckpointError):
        await wrong.start(
            _context(
                agent_id="agent-ckpt",
                host_session_id="session-ckpt",
                checkpoint=wrong_harness,
                resume_policy=ResumePolicy.REQUIRE,
            )
        )

    # NEW ignores a supplied checkpoint and starts an independent session.
    fresh = adapter.create()
    await fresh.start(
        _context(
            agent_id="agent-ckpt",
            host_session_id="session-ckpt",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.NEW,
        )
    )
    assert fresh.native_session_id != native_id
    recall_fresh = await fresh.send(HarnessInput("recall"))
    fresh_events = await collect_turn(fresh, recall_fresh.turn_id)
    fresh_terminal = terminal_of(fresh_events)
    assert fresh_terminal.result is not None and fresh_terminal.result.final_text == "Memory: <empty>"
    await fresh.stop()

    # IF_AVAILABLE with an unknown native session falls back to a fresh session.
    unknown_session = replace(checkpoint, native_session_id="mock-missing")
    optional = adapter.create()
    await optional.start(
        _context(
            agent_id="agent-ckpt",
            host_session_id="session-ckpt",
            checkpoint=unknown_session,
            resume_policy=ResumePolicy.IF_AVAILABLE,
        )
    )
    assert optional.native_session_id != native_id
    await optional.stop()


async def test_model_discovery_and_selection(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    options = await harness.list_models()
    assert [option.id for option in options] == ["mock-fast", "mock-smart"]

    first = await harness.send(HarnessInput("before"))
    first_terminal = terminal_of(await collect_turn(harness, first.turn_id))
    assert first_terminal.result is not None and first_terminal.result.metadata["model"] == "mock-fast"

    await harness.set_model(ModelSelection(model="mock-smart", effort="high"))
    second = await harness.send(HarnessInput("after"))
    second_terminal = terminal_of(await collect_turn(harness, second.turn_id))
    assert second_terminal.result is not None
    assert second_terminal.result.metadata["model"] == "mock-smart"
    assert second_terminal.result.metadata["effort"] == "high"

    with pytest.raises(ConfigurationError):
        await harness.set_model(ModelSelection(model="does-not-exist"))
    with pytest.raises(ConfigurationError):
        await harness.set_model(ModelSelection(effort="extreme"))

    # Failed selection attempts do not mutate the live selection.
    third = await harness.send(HarnessInput("still smart"))
    third_terminal = terminal_of(await collect_turn(harness, third.turn_id))
    assert third_terminal.result is not None and third_terminal.result.metadata["model"] == "mock-smart"
    await harness.stop()


async def test_unsupported_capabilities_fail_loudly(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    assert harness.info.supports(Capability.PAUSE_RESUME) is True
    with pytest.raises(StateError):
        await harness.pause()  # no active turn
    with pytest.raises(StateError):
        await harness.resume()  # not paused
    with pytest.raises(StateError):
        await harness.abort()
    with pytest.raises(StateError):
        await harness.send(HarnessInput("steer with no active turn"), mode=DeliveryMode.STEER)
    await harness.stop()


async def test_stop_during_active_turn_aborts_and_closes(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    first = await harness.send(HarnessInput("slow 0.02 500"))
    queued = await harness.send(HarnessInput("queued follow-up"))
    assert queued.accepted_mode is DeliveryMode.FOLLOW_UP

    await harness.stop()
    assert harness.state is HarnessState.STOPPED

    events = [envelope async for envelope in harness.events()]
    lifecycle = [envelope for envelope in events if isinstance(envelope.payload, TurnLifecycle)]
    phases = [envelope.payload.phase for envelope in lifecycle if isinstance(envelope.payload, TurnLifecycle)]
    assert phases[:2] == [TurnPhase.STARTED, TurnPhase.ABORTED]
    assert [envelope.turn_id for envelope in lifecycle[:2]] == [first.turn_id, first.turn_id]
    assert events[-1].payload.current is HarnessState.STOPPED
    sequences = [envelope.sequence for envelope in events]
    assert sequences == sorted(sequences) and len(set(sequences)) == len(sequences)
    assert not any(envelope.turn_id == queued.turn_id for envelope in events)

    first_envelopes = [envelope for envelope in events if envelope.turn_id == first.turn_id]
    first_terminal = terminal_of(first_envelopes)
    assert first_terminal.phase is TurnPhase.ABORTED
    assert first_terminal.result is not None and first_terminal.result.finish_reason == "aborted"


async def test_pause_resume_suspends_and_continues_active_turn(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("slow 0.005 200"))
    seen: list[Any] = []

    async def _collect() -> list[Any]:
        async for envelope in harness.turn_events(receipt.turn_id):
            seen.append(envelope)
        return seen

    collecting = asyncio.create_task(_collect())
    for _ in range(200):
        if any(
            isinstance(item.payload, OutputEvent) and item.payload.operation.value == "delta"
            for item in seen
        ):
            break
        await asyncio.sleep(0.005)

    await harness.pause()
    assert harness.state is HarnessState.PAUSED
    await asyncio.sleep(0.03)
    paused_count = len(seen)
    await asyncio.sleep(0.05)
    assert len(seen) == paused_count, "turn emitted events while paused"
    with pytest.raises(StateError):
        await harness.pause()
    with pytest.raises(StateError):
        await harness.send(HarnessInput("not accepted while paused"))

    await harness.resume()
    assert harness.state is HarnessState.RUNNING
    events = await asyncio.wait_for(collecting, timeout=5)
    assert_turn_invariants(events, receipt.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None and terminal.result.final_text == "Slow done."
    assert harness.state is HarnessState.IDLE
    await harness.stop()


async def test_abort_while_paused_ends_turn_and_recovers(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("slow 0.005 500"))
    collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id))
    await _wait_for_running(harness)
    await harness.pause()
    assert harness.state is HarnessState.PAUSED
    await harness.abort(mode=AbortMode.GRACEFUL)
    events = await asyncio.wait_for(collecting, timeout=5)
    assert_turn_invariants(events, receipt.turn_id)
    assert terminal_of(events).phase is TurnPhase.ABORTED
    assert harness.state is HarnessState.IDLE

    follow_up = await harness.send(HarnessInput("after paused abort"))
    after = await collect_turn(harness, follow_up.turn_id)
    assert terminal_of(after).phase is TurnPhase.FINISHED
    await harness.stop()


async def test_stop_while_paused_finishes_cycle(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("slow 0.005 500"))
    collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id))
    await _wait_for_running(harness)
    await harness.pause()
    await harness.stop()
    assert harness.state is HarnessState.STOPPED
    events = await asyncio.wait_for(collecting, timeout=5)
    assert terminal_of(events).phase is TurnPhase.ABORTED
    assert harness.active_turn is None


async def test_user_input_request_receives_host_answer(adapter) -> None:
    seen: list[UserInputRequest] = []

    async def handler(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(request_id=request.request_id, text="blue")

    harness = adapter.create()
    await harness.start(_context(user_inputs=handler))
    receipt = await harness.send(HarnessInput("ask:What is your favorite color?"))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None and terminal.result.final_text == "User answered: blue"
    assert len(seen) == 1
    assert seen[0].prompt == "What is your favorite color?"
    await harness.stop()


async def test_user_input_fails_loudly_without_handler(adapter) -> None:
    harness = adapter.create()
    await harness.start(_context())
    receipt = await harness.send(HarnessInput("ask:Anyone there?"))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FAILED
    assert terminal.result is not None and terminal.result.error is not None
    assert terminal.result.error.code == "user_input_unavailable"
    assert harness.state is HarnessState.IDLE
    await harness.stop()


async def test_abort_cancels_pending_user_input(adapter) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def handler(request: UserInputRequest) -> UserInputResponse:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return UserInputResponse(request_id=request.request_id, text="never")

    harness = adapter.create()
    await harness.start(_context(user_inputs=handler))
    receipt = await harness.send(HarnessInput("ask:wait forever"))
    collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id))
    await asyncio.wait_for(started.wait(), timeout=2)
    await harness.abort(mode=AbortMode.GRACEFUL)
    events = await asyncio.wait_for(collecting, timeout=5)
    assert terminal_of(events).phase is TurnPhase.ABORTED
    assert cancelled.is_set()
    assert harness.state is HarnessState.IDLE
    await harness.stop()


async def test_approval_handler_exception_fails_closed(adapter) -> None:
    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        raise RuntimeError("handler secret should not leak")

    harness = adapter.create()
    await harness.start(_context(approvals=handler))
    receipt = await harness.send(HarnessInput('tool:guarded {"approval": true}'))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
    assert tools[1].error == "approval denied: approval handler failed"
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None and terminal.result.final_text is not None
    assert "Tool denied: guarded" in terminal.result.final_text
    assert "handler secret" not in terminal.result.final_text
    await harness.stop()


async def test_abort_cancels_pending_approval(adapter) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ApprovalResponse(request_id=request.request_id, approved=True)

    harness = adapter.create()
    await harness.start(_context(approvals=handler))
    receipt = await harness.send(HarnessInput('tool:guarded {"approval": true}'))
    collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id))
    await asyncio.wait_for(started.wait(), timeout=2)
    await harness.abort(mode=AbortMode.GRACEFUL)
    events = await asyncio.wait_for(collecting, timeout=5)
    assert terminal_of(events).phase is TurnPhase.ABORTED
    assert cancelled.is_set()
    assert harness.state is HarnessState.IDLE
    await harness.stop()


async def test_portable_host_tool_is_invoked(adapter) -> None:
    calls: list[tuple[int, int]] = []

    async def add(a: int, b: int) -> int:
        calls.append((a, b))
        return a + b

    tool = HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}},
        handler=add,
    )
    harness = adapter.create()
    await harness.start(_context(tools=(tool,)))
    receipt = await harness.send(HarnessInput('tool:add {"a": 4, "b": 5}'))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [item.phase for item in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
    assert tools[0].arguments == {"a": 4, "b": 5}
    assert tools[1].result == 9
    assert calls == [(4, 5)]
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None and terminal.result.final_text == "Tool add completed: 9"
    await harness.stop()


async def test_portable_host_tool_approval_strips_control_flag(adapter) -> None:
    received: list[dict[str, Any]] = []

    def add(**arguments: Any) -> int:
        received.append(arguments)
        return int(arguments["a"]) + int(arguments["b"])

    async def allow(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=True)

    tool = HostTool(name="add", description="Add", handler=add)
    harness = adapter.create()
    await harness.start(_context(tools=(tool,), approvals=allow))
    receipt = await harness.send(HarnessInput('tool:add {"approval": true, "a": 1, "b": 2}'))
    events = await collect_turn(harness, receipt.turn_id)
    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert tools[-1].result == 3
    assert received == [{"a": 1, "b": 2}]
    await harness.stop()


async def test_portable_host_tool_error_emits_failed_event(adapter) -> None:
    def explode(**kwargs: Any) -> None:
        raise ValueError("portable boom")

    tool = HostTool(name="explode", description="Fail", handler=explode)
    harness = adapter.create()
    await harness.start(_context(tools=(tool,)))
    receipt = await harness.send(HarnessInput("tool:explode {}"))
    events = await collect_turn(harness, receipt.turn_id)
    assert_turn_invariants(events, receipt.turn_id)
    tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
    assert [item.phase for item in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
    assert tools[1].error is not None and "portable boom" in tools[1].error
    terminal = terminal_of(events)
    assert terminal.phase is TurnPhase.FINISHED
    assert terminal.result is not None
    assert terminal.result.final_text == "Tool explode failed: portable boom"
    assert harness.state is HarnessState.IDLE
    await harness.stop()
