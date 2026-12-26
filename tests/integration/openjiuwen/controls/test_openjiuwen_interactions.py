"""Integration tests for native openJiuwen interrupt and resume mapping."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from openjiuwen.core.foundation.llm import ToolMessage
from openjiuwen.core.runner.callback import AbortError
from openjiuwen.core.single_agent.interrupt import (
    InterruptRequest,
    ToolInterruptException,
)
from openjiuwen.core.single_agent.rail.base import AgentRail
from pydantic import Field

from harnessdeck import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    ToolEvent,
    TurnPhase,
    UserInputRequest,
    UserInputResponse,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from tests.contract.helpers import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for, make_add_tool


class _AskUserRequest(InterruptRequest):
    questions: list[dict[str, Any]] = Field(default_factory=list)


class _PermissionInterruptRail(AgentRail):
    priority = 90
    owner = "harnessdeck.test.permission"

    def __init__(self) -> None:
        self.answers: list[Any] = []

    async def before_tool_call(self, ctx: Any) -> None:
        call = getattr(ctx.inputs, "tool_call", None)
        if call is None:
            return
        answer = ctx.extra.get("_resume_interrupt_answers", {}).get(call.id, {}).get(self.owner)
        if answer is None:
            request = InterruptRequest(
                message="Approve native tool?",
                interrupt_kind="permission",
                interrupt_owner=self.owner,
            )
            raise AbortError(
                reason="native permission interrupt",
                cause=ToolInterruptException(request=request, tool_call=call),
                is_error=False,
            )
        self.answers.append(answer.value)
        if not answer.value.get("approved", False):
            feedback = str(answer.value.get("feedback") or "denied by native rail")
            ctx.extra.setdefault("_skip_tool_calls", {})[call.id] = True
            ctx.inputs.tool_result = feedback
            ctx.inputs.tool_msg = ToolMessage(content=feedback, tool_call_id=call.id)


class _AskUserInterruptRail(AgentRail):
    priority = 90
    owner = "harnessdeck.test.ask_user"

    def __init__(self) -> None:
        self.answers: list[Any] = []

    async def before_tool_call(self, ctx: Any) -> None:
        call = getattr(ctx.inputs, "tool_call", None)
        if call is None:
            return
        answer = ctx.extra.get("_resume_interrupt_answers", {}).get(call.id, {}).get(self.owner)
        if answer is None:
            request = _AskUserRequest(
                message="Need input",
                interrupt_kind="ask_user",
                interrupt_owner=self.owner,
                questions=[{"header": "Color", "question": "Favorite color?", "options": []}],
            )
            raise AbortError(
                reason="native ask-user interrupt",
                cause=ToolInterruptException(request=request, tool_call=call),
                is_error=False,
            )
        self.answers.append(answer.value)


class _UnsupportedInterruptRail(AgentRail):
    priority = 90
    owner = "harnessdeck.test.unsupported"

    async def before_tool_call(self, ctx: Any) -> None:
        call = getattr(ctx.inputs, "tool_call", None)
        if call is None:
            return
        request = InterruptRequest(
            message="Client tool requested",
            interrupt_kind="client_tool",
            interrupt_owner=self.owner,
        )
        raise AbortError(
            reason="native client tool interrupt",
            cause=ToolInterruptException(request=request, tool_call=call),
            is_error=False,
        )


async def test_native_permission_interrupt_allow(fake_openai: FakeOpenAIServer) -> None:
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True)

    rail = _PermissionInterruptRail()
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[rail])
    )
    await harness.start(context_for(approvals=approve))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        assert dict(seen[0].arguments) == {"a": 1, "b": 2}
        assert seen[0].reason == "Approve native tool?"
        assert rail.answers == [{"approved": True, "feedback": "", "auto_confirm": False}]

        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "The answer is 3."
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_native_permission_interrupt_deny(fake_openai: FakeOpenAIServer) -> None:
    async def deny(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="denied by native rail")

    rail = _PermissionInterruptRail()
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[rail])
    )
    await harness.start(context_for(approvals=deny))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert rail.answers == [
            {"approved": False, "feedback": "denied by native rail", "auto_confirm": False}
        ]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The tool call was denied."
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_native_permission_interrupt_fails_closed_without_handler(
    fake_openai: FakeOpenAIServer,
) -> None:
    rail = _PermissionInterruptRail()
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[rail])
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert rail.answers == [
            {"approved": False, "feedback": "no approval handler is configured", "auto_confirm": False}
        ]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The tool call was denied."
    finally:
        await harness.stop()


async def test_native_ask_user_interrupt_uses_user_input_handler(
    fake_openai: FakeOpenAIServer,
) -> None:
    seen: list[UserInputRequest] = []

    async def answer_user(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(request_id=request.request_id, answers={"Favorite color?": "blue"})

    rail = _AskUserInterruptRail()
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[rail])
    )
    await harness.start(context_for(user_inputs=answer_user))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert seen[0].prompt == "Need input"
        assert seen[0].questions == ({"header": "Color", "question": "Favorite color?", "options": []},)
        assert rail.answers == [{"answers": {"Favorite color?": "blue"}}]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "The answer is 3."
    finally:
        await harness.stop()


async def test_native_ask_user_without_handler_fails_turn(fake_openai: FakeOpenAIServer) -> None:
    rail = _AskUserInterruptRail()
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[rail])
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code == "user_input_unavailable"
        assert terminal.result.error.category == "interaction"
        assert harness.state is HarnessState.IDLE

        # A failed interaction must not poison the following turn with stale
        # paused-interrupt state from the previous turn.
        follow_up = await harness.send(HarnessInput("hello after interaction failure"))
        follow_events = await collect_turn(harness, follow_up.turn_id, timeout=20)
        follow_terminal = terminal_of(follow_events)
        assert follow_terminal.phase is TurnPhase.FINISHED, follow_terminal.result
        assert follow_terminal.result is not None
        assert follow_terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


async def test_abort_cancels_pending_native_ask_user(fake_openai: FakeOpenAIServer) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow_user_input(request: UserInputRequest) -> UserInputResponse:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return UserInputResponse(request_id=request.request_id, text="never")

    rail = _AskUserInterruptRail()
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[rail])
    )
    await harness.start(context_for(user_inputs=slow_user_input))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=20))
        await asyncio.wait_for(started.wait(), timeout=20)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert cancelled.is_set()
        assert harness.state is HarnessState.IDLE

        follow_up = await harness.send(HarnessInput("hello after abort"))
        follow_terminal = terminal_of(await collect_turn(harness, follow_up.turn_id, timeout=20))
        assert follow_terminal.phase is TurnPhase.FINISHED, follow_terminal.result
        assert follow_terminal.result is not None
        assert follow_terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


async def test_unsupported_native_interrupt_fails_turn(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], rails=[_UnsupportedInterruptRail()])
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code == "openjiuwen_interaction_unsupported"
        assert terminal.result.error.category == "interaction"
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()
