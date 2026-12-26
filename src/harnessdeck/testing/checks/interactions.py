"""Portable tool, approval, and user-input conformance checks."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

from ...core import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    Capability,
    EventEnvelope,
    HarnessInfo,
    HarnessInput,
    HarnessState,
    HostCapability,
    HostTool,
    LifecyclePhase,
    ToolEvent,
    TurnPhase,
    UserInputRequest,
    UserInputResponse,
)
from ..assertions import assert_turn_invariants, collect_turn, terminal_of
from ..conformance import ConformanceProfile


def _add_tool(calls: list[tuple[int, int]]) -> HostTool:
    async def add(a: int, b: int) -> int:
        calls.append((a, b))
        return a + b

    return HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
        },
        handler=add,
    )


def _explode_tool() -> HostTool:
    def explode(**kwargs: Any) -> None:
        raise ValueError("portable boom")

    return HostTool(name="explode", description="Fail.", handler=explode)


def _supports_host(info: HarnessInfo, capability: HostCapability) -> bool:
    return (
        capability in info.required_host_capabilities
        or capability in info.optional_host_capabilities
    )


def _tool_events(events: Sequence[EventEnvelope]) -> list[ToolEvent]:
    return [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]


async def check_portable_host_tool_is_invoked(profile: ConformanceProfile) -> None:
    """A portable HostTool receives arguments, runs, and emits result lifecycle."""

    calls: list[tuple[int, int]] = []
    tool = _add_tool(calls)
    scenario = profile.scenario("tool", tools=(tool,))
    if not scenario.adapter.info.supports(Capability.HOST_TOOLS):
        return
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = _tool_events(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.COMPLETED,
        ]
        assert tools[0].tool_call_id == tools[1].tool_call_id
        assert tools[0].name == "add"
        assert tools[0].arguments == {"a": 4, "b": 5}
        assert tools[1].result == 9
        assert calls == [(4, 5)]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def check_portable_host_tool_error_emits_failed_event(
    profile: ConformanceProfile,
) -> None:
    """An exploding HostTool emits a FAILED tool event without killing the turn."""

    tool = _explode_tool()
    scenario = profile.scenario("tool_error", tools=(tool,))
    if not scenario.adapter.info.supports(Capability.HOST_TOOLS):
        return
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = _tool_events(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        assert tools[1].error is not None and "portable boom" in tools[1].error
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def check_approval_allow_path(profile: ConformanceProfile) -> None:
    """Approved portable tool calls proceed and report completion."""

    scenario = _approval_scenario(profile)
    if scenario is None:
        return
    seen: list[ApprovalRequest] = []

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="looks safe")

    scenario = profile.scenario(
        "approval", tools=(_add_tool([]),), approvals=handler
    )
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        tools = _tool_events(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.COMPLETED,
        ]
        assert tools[1].result == 9
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def check_approval_deny_path(profile: ConformanceProfile) -> None:
    """Denied portable tool calls emit a FAILED tool event and finish the turn."""

    if _approval_scenario(profile) is None:
        return

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="not allowed")

    scenario = profile.scenario(
        "approval", tools=(_add_tool([]),), approvals=handler
    )
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = _tool_events(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        assert tools[1].error == "approval denied: not allowed"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def check_approval_fails_closed_without_handler(profile: ConformanceProfile) -> None:
    """An approval-required call without a handler fails closed."""

    if _approval_scenario(profile) is None:
        return
    scenario = profile.scenario("approval", tools=(_add_tool([]),))
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await asyncio.wait_for(
            collect_turn(harness, receipt.turn_id, timeout=20), timeout=20
        )
        assert_turn_invariants(events, receipt.turn_id)
        tools = _tool_events(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        assert tools[1].error == "approval denied: no approval handler is configured"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def check_approval_handler_exception_fails_closed(profile: ConformanceProfile) -> None:
    """A handler exception fails closed without leaking the exception text."""

    if _approval_scenario(profile) is None:
        return

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        raise RuntimeError("handler secret should not leak")

    scenario = profile.scenario(
        "approval", tools=(_add_tool([]),), approvals=handler
    )
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = _tool_events(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        assert tools[1].error == "approval denied: approval handler failed"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "handler secret" not in terminal.result.final_text
    finally:
        await harness.stop()


async def check_abort_cancels_pending_approval(profile: ConformanceProfile) -> None:
    """Aborting while an approval handler is pending cancels the handler."""

    if _approval_scenario(profile) is None:
        return
    if not profile.scenario("slow").adapter.info.supports(Capability.GRACEFUL_ABORT):
        return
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

    scenario = profile.scenario(
        "approval", tools=(_add_tool([]),), approvals=handler
    )
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=20))
        await asyncio.wait_for(started.wait(), timeout=20)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert cancelled.is_set()
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def check_user_input_request_receives_host_answer(profile: ConformanceProfile) -> None:
    """A user-input request reaches the host and its answer resumes the turn."""

    probe = profile.scenario("user_input")
    if not _supports_host(probe.adapter.info, HostCapability.USER_INPUT):
        return
    seen: list[UserInputRequest] = []

    async def handler(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        if request.questions:
            question = str(request.questions[0].get("question", request.prompt))
            return UserInputResponse(
                request_id=request.request_id, answers={question: "blue"}
            )
        return UserInputResponse(request_id=request.request_id, text="blue")

    scenario = profile.scenario("user_input", user_inputs=handler)
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert len(seen) == 1
        assert seen[0].request_id
        assert seen[0].prompt or seen[0].questions
        if scenario.expected_text is not None:
            assert terminal.result is not None
            assert terminal.result.final_text == scenario.expected_text
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def check_user_input_fails_without_handler(profile: ConformanceProfile) -> None:
    """A user-input request without a handler fails the turn with a safe code."""

    probe = profile.scenario("user_input")
    if not _supports_host(probe.adapter.info, HostCapability.USER_INPUT):
        return
    scenario = profile.scenario("user_input")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code == "user_input_unavailable"
        assert harness.state is HarnessState.IDLE

        recovery = profile.scenario("plain")
        follow_up = await harness.send(HarnessInput(recovery.prompt))
        follow_events = await collect_turn(harness, follow_up.turn_id, timeout=20)
        follow_terminal = terminal_of(follow_events)
        assert follow_terminal.phase is TurnPhase.FINISHED
        assert follow_terminal.result is not None
        if recovery.expected_text is not None:
            assert follow_terminal.result.final_text == recovery.expected_text
    finally:
        await harness.stop()


async def check_abort_cancels_pending_user_input(profile: ConformanceProfile) -> None:
    """Aborting while user input is pending cancels the handler and recovers."""

    probe = profile.scenario("user_input")
    if not _supports_host(probe.adapter.info, HostCapability.USER_INPUT):
        return
    if not probe.adapter.info.supports(Capability.GRACEFUL_ABORT):
        return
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

    scenario = profile.scenario("user_input", user_inputs=handler)
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=20))
        await asyncio.wait_for(started.wait(), timeout=20)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert cancelled.is_set()
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


def _approval_scenario(profile: ConformanceProfile) -> Any:
    probe = profile.scenario("approval", tools=(_add_tool([]),))
    if not _supports_host(probe.adapter.info, HostCapability.TOOL_APPROVAL):
        return None
    if not probe.adapter.info.supports(Capability.HOST_TOOLS):
        # The portable approval scenarios gate a portable HostTool call.
        return None
    return probe


__all__ = [
    "check_abort_cancels_pending_approval",
    "check_abort_cancels_pending_user_input",
    "check_approval_allow_path",
    "check_approval_deny_path",
    "check_approval_fails_closed_without_handler",
    "check_approval_handler_exception_fails_closed",
    "check_portable_host_tool_error_emits_failed_event",
    "check_portable_host_tool_is_invoked",
    "check_user_input_fails_without_handler",
    "check_user_input_request_receives_host_answer",
]
