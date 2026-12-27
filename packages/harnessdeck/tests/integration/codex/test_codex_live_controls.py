"""Opt-in live tests for Codex host tools, approvals, and abort handling."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from harnessdeck import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    HarnessInput,
    LifecyclePhase,
    Runtime,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.codex.helpers import add_tool
from tests.integration.codex.live_helpers import (
    live_codex_available,
    live_config,
    live_context,
    live_enabled,
)

if not live_enabled():
    pytest.skip(
        "set HARNESSDECK_CODEX_LIVE=1 (and authenticate Codex) to run live control tests",
        allow_module_level=True,
    )
if not live_codex_available():
    pytest.skip(
        "codex CLI not found; put it on PATH or set HARNESSDECK_CODEX_BIN",
        allow_module_level=True,
    )

LIVE_TIMEOUT_S = 180.0
_TOOL_PROMPT = "Use the add tool to add 21 and 21. Reply with just the number."


async def test_live_host_tool_with_approval(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="live test")

    harness = Runtime().registry.create(
        "codex", live_config(workspace, require_tool_approval=True)
    )
    await harness.start(
        live_context(
            workspace,
            instructions="Use the add tool for arithmetic and reply briefly.",
            tools=(add_tool(),),
            approvals=approve,
        )
    )
    try:
        receipt = await harness.send(HarnessInput(_TOOL_PROMPT))
        events = await collect_turn(harness, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        tools = [e.payload for e in events if isinstance(e.payload, ToolEvent)]
        assert tools and any(tool.phase is LifecyclePhase.COMPLETED for tool in tools)
        assert any(tool.result == 42 for tool in tools)
        assert seen and seen[0].tool_name == "add"
    finally:
        await harness.stop()


async def test_live_host_tool_denied_fails_closed(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    async def deny(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="denied live")

    harness = Runtime().registry.create(
        "codex", live_config(workspace, require_tool_approval=True)
    )
    await harness.start(
        live_context(
            workspace,
            instructions="Use the add tool for arithmetic and reply briefly.",
            tools=(add_tool(),),
            approvals=deny,
        )
    )
    try:
        receipt = await harness.send(HarnessInput(_TOOL_PROMPT))
        events = await collect_turn(harness, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        tools = [e.payload for e in events if isinstance(e.payload, ToolEvent)]
        denied = [tool for tool in tools if tool.phase is LifecyclePhase.FAILED]
        assert denied
        assert denied[0].error is not None
        assert "approval denied: denied live" in denied[0].error
    finally:
        await harness.stop()


async def test_live_graceful_and_force_abort_recovery(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    harness = Runtime().registry.create("codex", live_config(workspace))
    await harness.start(live_context(workspace))
    try:
        prompt = (
            "Write a detailed 20-step checklist for shipping a software release. "
            "Put each step on its own line."
        )
        graceful = await harness.send(HarnessInput(prompt))
        await asyncio.sleep(1.0)
        await harness.abort(mode=AbortMode.GRACEFUL)
        graceful_events = await collect_turn(
            harness, graceful.turn_id, timeout=LIVE_TIMEOUT_S
        )
        assert terminal_of(graceful_events).phase in {
            TurnPhase.ABORTED,
            TurnPhase.FINISHED,
        }

        forced = await harness.send(HarnessInput(prompt))
        await asyncio.sleep(0.5)
        await harness.abort(mode=AbortMode.FORCE)
        forced_events = await collect_turn(harness, forced.turn_id, timeout=30.0)
        assert terminal_of(forced_events).phase is TurnPhase.ABORTED

        recovery = await harness.send(HarnessInput("Reply with exactly: recovered"))
        recovery_events = await collect_turn(
            harness, recovery.turn_id, timeout=LIVE_TIMEOUT_S
        )
        assert terminal_of(recovery_events).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()
