"""Fake app-server tests for Codex approvals and user-input requests."""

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
from tests.integration.codex.helpers import (
    codex_config,
    make_context,
    read_fake_state,
    requests_for,
    response_for,
)


def _approval_handler(approved: bool) -> tuple[Any, list[ApprovalRequest]]:
    seen: list[ApprovalRequest] = []

    async def handler(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(
            request_id=request.request_id,
            approved=approved,
            reason="test says yes" if approved else "not allowed",
        )

    return handler, seen


def _tool_events(events: list[Any]) -> list[ToolEvent]:
    return [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]


@pytest.mark.parametrize(
    (
        "prompt",
        "approved",
        "expected_final",
        "expected_phase",
        "expected_tool",
        "expected_error",
        "request_method",
    ),
    [
        (
            "command approval please",
            True,
            "Command approved and ran.",
            LifecyclePhase.COMPLETED,
            "command_execution",
            None,
            "item/commandExecution/requestApproval",
        ),
        (
            "command approval please",
            False,
            "Command declined.",
            LifecyclePhase.FAILED,
            "command_execution",
            "command declined",
            "item/commandExecution/requestApproval",
        ),
        (
            "file approval please",
            True,
            "Edit approved.",
            LifecyclePhase.COMPLETED,
            "file_change",
            None,
            "item/fileChange/requestApproval",
        ),
        (
            "file approval please",
            False,
            "Edit declined.",
            LifecyclePhase.FAILED,
            "file_change",
            "file change declined",
            "item/fileChange/requestApproval",
        ),
    ],
)
async def test_builtin_command_and_file_approvals(
    codex_fake_launcher: None,
    codex_state_file: Path,
    prompt: str,
    approved: bool,
    expected_final: str,
    expected_phase: LifecyclePhase,
    expected_tool: str,
    expected_error: str | None,
    request_method: str,
) -> None:
    handler, seen = _approval_handler(approved)
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        receipt = await harness.send(HarnessInput(prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == expected_final
        tools = _tool_events(events)
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, expected_phase]
        assert tools[0].name == expected_tool
        assert tools[0].tool_call_id == tools[1].tool_call_id
        if expected_error is not None:
            assert tools[1].error == expected_error
        assert len(seen) == 1
        assert seen[0].tool_name == expected_tool
        assert seen[0].reason
        state = read_fake_state(codex_state_file)
        responses = response_for(state, request_method)
        assert responses
        decision = responses[-1]["result"]["decision"]
        assert decision == ("accept" if approved else "decline")
        if expected_tool == "command_execution":
            assert seen[0].arguments["command"] == "echo hello"
            if approved:
                assert tools[1].result == {"exit_code": 0, "output": "hello\n"}
            else:
                assert tools[1].result is None
        elif approved:
            assert tools[1].result["changes"][0]["path"] == "demo.txt"
        else:
            assert tools[1].result is None
    finally:
        await harness.stop()


async def test_builtin_approval_without_handler_fails_closed(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("command approval please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "Command declined."
        state = read_fake_state(codex_state_file)
        responses = response_for(state, "item/commandExecution/requestApproval")
        assert responses[-1]["result"]["decision"] == "decline"
    finally:
        await harness.stop()


async def test_abort_cancels_pending_command_approval_and_recovers(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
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

    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        receipt = await harness.send(HarnessInput("command approval please"))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=20))
        await asyncio.wait_for(started.wait(), timeout=20)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert cancelled.is_set()
        assert harness.state is HarnessState.IDLE
        recovery = await harness.send(HarnessInput("hello recovery"))
        recovery_events = await collect_turn(harness, recovery.turn_id, timeout=20)
        assert terminal_of(recovery_events).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


@pytest.mark.parametrize("approved", [True, False])
async def test_permissions_approval_routes_to_host(
    codex_fake_launcher: None,
    codex_state_file: Path,
    approved: bool,
) -> None:
    handler, seen = _approval_handler(approved)
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        receipt = await harness.send(HarnessInput("permissions approval please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == (
            "Permissions granted." if approved else "Permissions denied."
        )
        assert len(seen) == 1
        assert seen[0].tool_name == "permissions"
        assert seen[0].arguments["reason"] == "Demo permissions request"
        assert seen[0].arguments["permissions"]["network"] == {"enabled": True}
        assert seen[0].arguments["permissions"]["fileSystem"]["read"]
        state = read_fake_state(codex_state_file)
        response = response_for(state, "item/permissions/requestApproval")[-1]["result"]
        assert response["scope"] == "turn"
        if approved:
            assert response["permissions"] == seen[0].arguments["permissions"]
        else:
            assert response["permissions"] == {}
    finally:
        await harness.stop()


async def test_permissions_request_without_handler_fails_closed(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("permissions approval please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Permissions denied."
        state = read_fake_state(codex_state_file)
        response = response_for(state, "item/permissions/requestApproval")[-1]["result"]
        assert response == {"permissions": {}, "scope": "turn"}
    finally:
        await harness.stop()


async def test_form_elicitation_uses_user_input_and_schema_types(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    seen: list[UserInputRequest] = []

    async def handler(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(
            request_id=request.request_id,
            answers={"color": "blue", "Count": "3", "confirm": "yes"},
        )

    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context(user_inputs=handler))
    try:
        receipt = await harness.send(HarnessInput("elicitation please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == (
            "Elicitation accepted: color=blue, count=3, confirm=True."
        )
        assert len(seen) == 1
        request = seen[0]
        assert request.prompt == "Configure the demo"
        assert [question["id"] for question in request.questions] == [
            "color",
            "count",
            "confirm",
        ]
        assert [option["label"] for option in request.questions[0]["options"]] == [
            "blue",
            "red",
        ]
        assert request.metadata["server_name"] == "demo-mcp"
        assert request.metadata["elicitation_mode"] == "form"
        state = read_fake_state(codex_state_file)
        assert response_for(state, "mcpServer/elicitation/request")[-1]["result"] == {
            "action": "accept",
            "content": {"color": "blue", "count": 3, "confirm": True},
        }
    finally:
        await harness.stop()


async def test_form_elicitation_without_handler_declines(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("elicitation please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Elicitation decline."
        state = read_fake_state(codex_state_file)
        assert response_for(state, "mcpServer/elicitation/request")[-1]["result"] == {
            "action": "decline",
            "content": None,
        }
    finally:
        await harness.stop()


@pytest.mark.parametrize("approved", [True, False])
async def test_url_elicitation_routes_to_approvals(
    codex_fake_launcher: None,
    codex_state_file: Path,
    approved: bool,
) -> None:
    handler, seen = _approval_handler(approved)
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context(approvals=handler))
    try:
        receipt = await harness.send(HarnessInput("url elicitation please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == (
            "URL elicitation accept." if approved else "URL elicitation decline."
        )
        assert seen and seen[0].tool_name == "mcp_elicitation"
        assert seen[0].arguments["url"] == "https://example.test/consent"
        assert seen[0].arguments["elicitation_id"] == "el-1"
        state = read_fake_state(codex_state_file)
        assert response_for(state, "mcpServer/elicitation/request")[-1]["result"] == {
            "action": "accept" if approved else "decline",
            "content": None,
        }
    finally:
        await harness.stop()


async def test_external_chatgpt_auth_login_and_refresh(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    calls: list[tuple[str | None, str | None]] = []

    async def provider(*, reason: str | None, previous_account_id: str | None) -> Any:
        calls.append((reason, previous_account_id))
        if reason is None:
            return {
                "access_token": "initial-access-token",
                "account_id": "acct-1",
                "plan_type": "plus",
            }
        return {
            "accessToken": "refreshed-access-token",
            "chatgptAccountId": "acct-1",
            "chatgptPlanType": "plus",
        }

    config = codex_config(codex_state_file, chatgpt_auth_provider=provider)
    assert "chatgpt_auth_provider" not in harness_config_repr(config)
    harness = Runtime().registry.create("codex", config)
    await harness.start(make_context())
    try:
        state = read_fake_state(codex_state_file)
        login = requests_for(state, "account/login/start")[0]["params"]
        assert login == {
            "type": "chatgptAuthTokens",
            "accessToken": "initial-access-token",
            "chatgptAccountId": "acct-1",
            "chatgptPlanType": "plus",
        }
        receipt = await harness.send(HarnessInput("token refresh please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Token refreshed."
        assert calls == [(None, None), ("unauthorized", "acct-old")]
        state = read_fake_state(codex_state_file)
        refresh = response_for(state, "account/chatgptAuthTokens/refresh")[-1]["result"]
        assert refresh == {
            "accessToken": "refreshed-access-token",
            "chatgptAccountId": "acct-1",
            "chatgptPlanType": "plus",
        }
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        rendered = f"{checkpoint.data!r} {checkpoint!r}"
        assert "initial-access-token" not in rendered
        assert "refreshed-access-token" not in rendered
    finally:
        await harness.stop()


def harness_config_repr(config: dict[str, Any]) -> str:
    from harnessdeck.harnesses.codex import CodexConfig

    return repr(CodexConfig.from_mapping(config))


async def test_external_chatgpt_refresh_without_provider_returns_error(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("token refresh please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Token refresh failed."
        state = read_fake_state(codex_state_file)
        response = response_for(state, "account/chatgptAuthTokens/refresh")[-1]
        assert response["error"]["code"] == -32601
        assert "chatgpt_auth_provider" in response["error"]["message"]
        assert "accessToken" not in str(response["result"])
    finally:
        await harness.stop()


async def test_user_input_answers_by_question_id_and_metadata(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    seen: list[UserInputRequest] = []

    async def handler(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(request_id=request.request_id, answers={"color": "red"})

    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context(user_inputs=handler))
    try:
        receipt = await harness.send(HarnessInput("Please ask the user which color to pick."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The answer is red."
        assert len(seen) == 1
        request = seen[0]
        assert request.prompt == "Which color should I pick?"
        assert request.questions[0]["id"] == "color"
        assert request.questions[0]["header"] == "Color"
        assert [option["label"] for option in request.questions[0]["options"]] == ["blue", "red"]
        assert request.metadata["thread_id"] == harness.native_session_id
        assert request.metadata["turn_id"]
        assert request.metadata["item_id"] == "input-1"
        assert request.metadata["is_blocking"] is True
        state = read_fake_state(codex_state_file)
        responses = response_for(state, "item/tool/requestUserInput")
        assert responses[-1]["result"] == {"answers": {"color": {"answers": ["red"]}}}
    finally:
        await harness.stop()
