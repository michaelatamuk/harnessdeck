"""Fake ACP agent tests for permissions, elicitation, and filesystem callbacks."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    AbortMode,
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
from tests.integration.acp.helpers import (
    acp_config,
    client_responses_for,
    make_context,
    read_fake_state,
)


async def _send(harness: Any, prompt: str) -> list[Any]:
    receipt = await harness.send(HarnessInput(prompt))
    return await collect_turn(harness, receipt.turn_id, timeout=20)


def _tools(events: list[Any]) -> list[ToolEvent]:
    return [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]


@pytest.mark.parametrize(
    (
        "approved",
        "expected_option",
        "expected_phase",
        "expected_final",
        "expected_error",
        "expected_result",
    ),
    [
        (
            True,
            "allow-once",
            LifecyclePhase.COMPLETED,
            "Approved and ran.",
            None,
            {"deployed": True},
        ),
        (
            False,
            "reject-once",
            LifecyclePhase.FAILED,
            "Approval denied.",
            "approval denied",
            None,
        ),
    ],
)
async def test_permission_allow_and_deny_paths(
    acp_state_file: Path,
    approved: bool,
    expected_option: str,
    expected_phase: LifecyclePhase,
    expected_final: str,
    expected_error: str | None,
    expected_result: Any,
) -> None:
    seen: list[ApprovalRequest] = []

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(
            request_id=request.request_id, approved=approved, reason="test policy"
        )

    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        events = await _send(harness, "Please needs approval to deploy the staging service.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == expected_final
        assert harness.state is HarnessState.IDLE
        assert len(seen) == 1
        request = seen[0]
        assert request.tool_name == "deploy"
        assert request.reason == "Deploy staging"
        assert request.tool_call_id.startswith("call_")
        assert request.arguments == {"target": "staging", "acp_kind": "execute"}
        tools = _tools(events)
        assert [item.phase for item in tools] == [LifecyclePhase.STARTED, expected_phase]
        assert tools[0].tool_call_id == request.tool_call_id
        assert tools[0].name == "deploy"
        assert tools[0].arguments == {"target": "staging"}
        if expected_error is None:
            assert tools[1].result == expected_result
        else:
            assert tools[1].error == expected_error
        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "session/request_permission")
        assert responses[-1]["result"] == {
            "outcome": {"outcome": "selected", "optionId": expected_option}
        }
        assert responses[-1]["error"] is None
    finally:
        await harness.stop()


async def test_permission_fails_closed_without_handler_or_on_handler_error(
    acp_state_file: Path,
) -> None:
    without_handler = Runtime().registry.create("acp", acp_config(acp_state_file))
    await without_handler.start(make_context())
    try:
        events = await _send(without_handler, "Please needs approval to deploy.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Approval denied."
        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "session/request_permission")
        assert responses[-1]["result"] == {
            "outcome": {"outcome": "selected", "optionId": "reject-once"}
        }
    finally:
        await without_handler.stop()

    async def failing_handler(request: ApprovalRequest) -> ApprovalResponse:
        _ = request
        raise RuntimeError("handler secret should not leak")

    with_failure = Runtime().registry.create("acp", acp_config(acp_state_file))
    await with_failure.start(make_context(approvals=failing_handler))
    try:
        events = await _send(with_failure, "Please needs approval to deploy.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Approval denied."
        assert "handler secret" not in terminal.result.final_text
        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "session/request_permission")
        assert responses[-1]["result"] == {
            "outcome": {"outcome": "selected", "optionId": "reject-once"}
        }
    finally:
        await with_failure.stop()


async def test_abort_cancels_pending_permission_and_recovers(acp_state_file: Path) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        _ = request
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ApprovalResponse(request_id=request.request_id, approved=True)

    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        receipt = await harness.send(HarnessInput("Please needs approval to deploy."))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=20))
        await asyncio.wait_for(started.wait(), timeout=20)
        assert harness.state is HarnessState.RUNNING
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert cancelled.is_set()
        assert harness.state is HarnessState.IDLE
        recovery = await harness.send(HarnessInput("hello after abort"))
        recovery_events = await collect_turn(harness, recovery.turn_id, timeout=20)
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


@pytest.mark.parametrize(
    ("prompt", "answers", "expected_result", "expected_final"),
    [
        (
            "Please ask the user which color to pick.",
            {"Which color do you pick?": "blue"},
            {"action": "accept", "content": {"color": "blue"}},
            "The answer is blue.",
        ),
        (
            "ask freeform color please",
            {"Your favorite color?": "purple"},
            {"action": "accept", "content": {"color": "purple"}},
            "The answer is purple.",
        ),
    ],
)
async def test_elicitation_form_answers_are_mapped(
    acp_state_file: Path,
    prompt: str,
    answers: dict[str, str],
    expected_result: Any,
    expected_final: str,
) -> None:
    seen: list[UserInputRequest] = []

    async def handler(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        key = request.questions[0]["question"]
        value = answers.get(key, answers.get("Your favorite color?", "blue"))
        return UserInputResponse(request_id=request.request_id, answers={key: value})

    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context(user_inputs=handler))
    try:
        events = await _send(harness, prompt)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == expected_final
        assert harness.state is HarnessState.IDLE
        assert len(seen) == 1
        request = seen[0]
        assert request.request_id.startswith("input-")
        assert request.prompt in {"Which color do you pick?", "Your favorite color?"}
        assert request.questions[0]["id"] == "color"
        assert request.metadata["source"] == "acp"
        assert request.metadata["mode"] == "form"
        assert request.metadata["session_id"] == harness.native_session_id

        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "elicitation/create")
        assert responses[-1]["result"] == expected_result
        assert responses[-1]["error"] is None
    finally:
        await harness.stop()


async def test_elicitation_decline_and_url_mode(acp_state_file: Path) -> None:
    called = False

    async def decline_handler(request: UserInputRequest) -> UserInputResponse:
        nonlocal called
        called = True
        return UserInputResponse(request_id=request.request_id, answers={})

    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context(user_inputs=decline_handler))
    try:
        events = await _send(harness, "Please ask the user which color to pick.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "User declined."
        assert called is True
        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "elicitation/create")
        assert responses[-1]["result"] == {"action": "decline"}

        called = False
        url_events = await _send(harness, "ask url now")
        url_terminal = terminal_of(url_events)
        assert url_terminal.phase is TurnPhase.FINISHED
        assert url_terminal.result is not None
        assert url_terminal.result.final_text == "URL elicitation rejected."
        assert called is False
        state = read_fake_state(acp_state_file)
        url_responses = client_responses_for(state, "elicitation/create")
        assert url_responses[-1]["result"] is None
        assert url_responses[-1]["error"]["code"] == -32602
    finally:
        await harness.stop()


async def test_elicitation_fails_closed_without_handler_and_on_handler_error(
    acp_state_file: Path,
) -> None:
    without_handler = Runtime().registry.create("acp", acp_config(acp_state_file))
    await without_handler.start(make_context())
    try:
        events = await _send(without_handler, "Please ask the user which color to pick.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == "user_input_unavailable"
        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "elicitation/create")
        assert responses[-1]["error"]["code"] == -32602
        recovery = await without_handler.send(HarnessInput("hello recovery"))
        recovery_terminal = terminal_of(
            await collect_turn(without_handler, recovery.turn_id, timeout=20)
        )
        assert recovery_terminal.phase is TurnPhase.FINISHED
    finally:
        await without_handler.stop()

    async def failing_handler(request: UserInputRequest) -> UserInputResponse:
        _ = request
        raise RuntimeError("handler secret should not leak")

    with_failure = Runtime().registry.create("acp", acp_config(acp_state_file))
    await with_failure.start(make_context(user_inputs=failing_handler))
    try:
        events = await _send(with_failure, "Please ask the user which color to pick.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == "user_input_handler_failed"
        assert "handler secret" not in terminal.result.error.message
        state = read_fake_state(acp_state_file)
        responses = client_responses_for(state, "elicitation/create")
        assert responses[-1]["result"] == {"action": "cancel"}
        recovery = await with_failure.send(HarnessInput("hello recovery"))
        recovery_terminal = terminal_of(
            await collect_turn(with_failure, recovery.turn_id, timeout=20)
        )
        assert recovery_terminal.phase is TurnPhase.FINISHED
    finally:
        await with_failure.stop()


async def test_filesystem_roundtrip_and_workspace_escape(
    acp_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    harness = Runtime().registry.create(
        "acp", acp_config(acp_state_file, cwd=str(workspace))
    )
    await harness.start(make_context(workspace=str(workspace), instructions=""))
    try:
        events = await _send(harness, "fs roundtrip please")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert (terminal.result.final_text or "").strip() == "fs read: line2"
        note = workspace / "fs_note.txt"
        assert note.read_text(encoding="utf-8") == "line1\nline2\nline3"

        escape_events = await _send(harness, "fs escape please")
        escape_terminal = terminal_of(escape_events)
        assert escape_terminal.phase is TurnPhase.FINISHED
        assert escape_terminal.result is not None
        assert escape_terminal.result.final_text == "fs rejected: -32602"
        assert not (workspace.parent / "escape.txt").exists()
        state = read_fake_state(acp_state_file)
        assert client_responses_for(state, "fs/write_text_file")[-1]["error"]["code"] == -32602
    finally:
        await harness.stop()
