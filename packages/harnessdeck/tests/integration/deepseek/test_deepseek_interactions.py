"""Fake runtime tests for DeepSeek approvals and native user questions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    ApprovalRequest,
    ApprovalResponse,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    Runtime,
    ToolEvent,
    TurnPhase,
    UserInputRequest,
    UserInputResponse,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.deepseek.helpers import (
    client_responses_for,
    deepseek_config,
    make_context,
    read_fake_state,
    requests_for,
)

_APPROVAL_PROMPT = "Please needs approval to deploy the staging service."
_QUESTION_PROMPT = "Please ask the user which color to pick."


async def _send(harness: Any, prompt: str) -> list[Any]:
    receipt = await harness.send(HarnessInput(prompt))
    return await collect_turn(harness, receipt.turn_id, timeout=20)


def _tools(events: list[Any]) -> list[ToolEvent]:
    return [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]


@pytest.mark.parametrize(
    (
        "approved",
        "expected_outcome",
        "expected_phase",
        "expected_final",
        "expected_error",
        "expected_result",
    ),
    [
        (
            True,
            "allowed-once",
            LifecyclePhase.COMPLETED,
            "Approved and ran.",
            None,
            {"deployed": True},
        ),
        (False, "rejected", LifecyclePhase.FAILED, "Approval denied.", "approval denied", None),
    ],
)
async def test_approval_allow_and_deny_paths(
    deepseek_fake_launcher: None,
    deepseek_state_file: Path,
    approved: bool,
    expected_outcome: str,
    expected_phase: LifecyclePhase,
    expected_final: str,
    expected_error: str | None,
    expected_result: Any,
) -> None:
    seen: list[ApprovalRequest] = []

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(
            request_id=request.request_id,
            approved=approved,
            reason="test policy",
        )

    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        events = await _send(harness, _APPROVAL_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == expected_final
        assert harness.state is HarnessState.IDLE
        assert len(seen) == 1
        request = seen[0]
        assert request.tool_name == "deploy"
        assert request.reason == "deploy needs human approval"
        assert request.arguments == {
            "session_id": harness.native_session_id,
            "reason": "deploy needs human approval",
        }
        tools = _tools(events)
        assert [item.phase for item in tools] == [LifecyclePhase.STARTED, expected_phase]
        assert tools[0].tool_call_id == request.tool_call_id
        assert tools[0].arguments == {"target": "staging"}
        if expected_error is None:
            assert tools[1].result == expected_result
        else:
            assert tools[1].error == expected_error

        state = read_fake_state(deepseek_state_file)
        responses = client_responses_for(state, "approval/request")
        assert responses[-1]["result"] == {"outcome": expected_outcome}
        assert responses[-1]["error"] is None
    finally:
        await harness.stop()


async def test_approval_fails_closed_without_handler(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await harness.start(make_context())
    try:
        events = await _send(harness, _APPROVAL_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Approval denied."
        tools = _tools(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        state = read_fake_state(deepseek_state_file)
        responses = client_responses_for(state, "approval/request")
        assert responses[-1]["result"] == {"outcome": "rejected"}
    finally:
        await harness.stop()


async def test_approval_handler_exception_fails_closed(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        _ = request
        raise RuntimeError("handler secret should not leak")

    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        events = await _send(harness, _APPROVAL_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Approval denied."
        assert "handler secret" not in terminal.result.final_text
        state = read_fake_state(deepseek_state_file)
        responses = client_responses_for(state, "approval/request")
        assert responses[-1]["result"] == {"outcome": "rejected"}
    finally:
        await harness.stop()


async def test_approval_toggle_disables_server_requests(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    seen: list[ApprovalRequest] = []

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True)

    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file, approval_requests=False)
    )
    await harness.start(make_context(approvals=handler))
    try:
        events = await _send(harness, _APPROVAL_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Approval denied."
        assert seen == []
        state = read_fake_state(deepseek_state_file)
        init = requests_for(state, "initialize")[-1]["params"]
        assert "approvalRequests" not in init
        assert client_responses_for(state, "approval/request") == []
    finally:
        await harness.stop()


@pytest.mark.parametrize(
    ("host_answer", "expected_selected", "expected_custom", "expected_final"),
    [
        (
            {"answers": {"Which color do you pick?": "blue"}},
            ["blue"],
            None,
            "The answer is blue.",
        ),
        (
            {"answers": {"color": "green"}},
            ["green"],
            None,
            "The answer is green.",
        ),
        (
            {"answers": {"color": "purple"}},
            [],
            "purple",
            "The answer is purple.",
        ),
        ({"text": "blue"}, ["blue"], None, "The answer is blue."),
    ],
)
async def test_user_question_answers_are_mapped_to_wire_shape(
    deepseek_fake_launcher: None,
    deepseek_state_file: Path,
    host_answer: dict[str, Any],
    expected_selected: list[str],
    expected_custom: str | None,
    expected_final: str,
) -> None:
    seen: list[UserInputRequest] = []

    async def handler(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(request_id=request.request_id, **host_answer)

    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await harness.start(make_context(user_inputs=handler))
    try:
        events = await _send(harness, _QUESTION_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == expected_final
        assert harness.state is HarnessState.IDLE
        assert len(seen) == 1
        request = seen[0]
        assert request.request_id.startswith("input-")
        assert request.prompt == "Which color do you pick?"
        assert request.questions[0]["id"] == "color"
        assert request.questions[0]["options"][0]["label"] == "blue"
        assert request.metadata["source"] == "deepseek"
        assert request.metadata["session_id"] == harness.native_session_id
        assert str(request.metadata["request_id"]).startswith("q-")

        state = read_fake_state(deepseek_state_file)
        responses = client_responses_for(state, "user-question/ask")
        assert len(responses) == 1
        expected_item: dict[str, Any] = {"id": "color", "selected": expected_selected}
        if expected_custom is not None:
            expected_item["custom"] = expected_custom
        assert responses[0]["result"] == {"answers": [expected_item]}
        assert responses[0]["error"] is None
    finally:
        await harness.stop()


async def test_user_question_fails_closed_without_handler(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await harness.start(make_context())
    try:
        events = await _send(harness, _QUESTION_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == "user_input_unavailable"
        assert harness.state is HarnessState.IDLE
        state = read_fake_state(deepseek_state_file)
        responses = client_responses_for(state, "user-question/ask")
        assert responses[-1]["result"] == {"cancelled": True}

        recovery_events = await _send(harness, "recover with a plain prompt")
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


async def test_user_question_handler_exception_fails_safely(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    async def handler(request: UserInputRequest) -> UserInputResponse:
        _ = request
        raise RuntimeError("handler secret should not leak")

    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await harness.start(make_context(user_inputs=handler))
    try:
        events = await _send(harness, _QUESTION_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == "user_input_handler_failed"
        assert "handler secret" not in terminal.result.error.message
        assert harness.state is HarnessState.IDLE
        state = read_fake_state(deepseek_state_file)
        responses = client_responses_for(state, "user-question/ask")
        assert responses[-1]["result"] == {"cancelled": True}

        recovery_events = await _send(harness, "recover with a plain prompt")
        assert terminal_of(recovery_events).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_user_questions_toggle_disables_native_question_capability(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    called = False

    async def handler(request: UserInputRequest) -> UserInputResponse:
        nonlocal called
        called = True
        return UserInputResponse(request_id=request.request_id, text="blue")

    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file, user_questions=False)
    )
    await harness.start(make_context(user_inputs=handler))
    try:
        events = await _send(harness, _QUESTION_PROMPT)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == "deepseek_error"
        assert "NO_PROVIDER" in terminal.result.error.message
        assert called is False
        state = read_fake_state(deepseek_state_file)
        init = requests_for(state, "initialize")[-1]["params"]
        assert "capabilities" not in init
        assert client_responses_for(state, "user-question/ask") == []
    finally:
        await harness.stop()
