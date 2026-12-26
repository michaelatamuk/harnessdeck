"""Opt-in live tests for Claude abort and approval behavior.

Run only with ``HARNESSDECK_CLAUDE_LIVE=1`` and valid Claude auth.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

pytest.importorskip("claude_agent_sdk")

from harnessdeck import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    HarnessContext,
    HarnessInput,
    HarnessState,
    HostTool,
    LifecyclePhase,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.harnesses.claude import ClaudeAdapter
from harnessdeck.testing import collect_turn, terminal_of

if os.getenv("HARNESSDECK_CLAUDE_LIVE", "").strip().lower() not in {"1", "true", "yes"}:
    pytest.skip(
        "set HARNESSDECK_CLAUDE_LIVE=1 (and authenticate Claude Code) to run live tests",
        allow_module_level=True,
    )

TIMEOUT_S = 180.0


def _context(**overrides: object) -> HarnessContext:
    values: dict[str, object] = {
        "agent_name": "claude-live-controls",
        "instructions": "Be brief and call the add tool when explicitly asked.",
    }
    values.update(overrides)
    return HarnessContext(**values)  # type: ignore[arg-type]


def _config(cwd: Path, **overrides: object) -> dict[str, object]:
    model = os.getenv("CLAUDE_LIVE_MODEL", "").strip()
    config: dict[str, object] = {"cwd": str(cwd), "setting_sources": [], "max_turns": 5}
    if model:
        config["model"] = model
    config.update(overrides)
    return config


def _tool() -> HostTool:
    return HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
        handler=lambda a, b: a + b,
    )


@pytest.mark.parametrize("mode", [AbortMode.GRACEFUL, AbortMode.FORCE])
async def test_claude_live_abort_then_follow_up(tmp_path: Path, mode: AbortMode) -> None:
    harness = ClaudeAdapter().create(_config(tmp_path))
    await harness.start(_context())
    try:
        receipt = await harness.send(
            HarnessInput("Write a 200-line numbered list of software release checklist items.")
        )
        await asyncio.sleep(0.05)
        await harness.abort(mode=mode)
        events = await collect_turn(harness, receipt.turn_id, timeout=TIMEOUT_S)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
        follow_up = await harness.send(HarnessInput("Reply with exactly: ALIVE"))
        terminal = terminal_of(
            await collect_turn(harness, follow_up.turn_id, timeout=TIMEOUT_S)
        )
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_claude_live_approval_allow_and_deny(tmp_path: Path) -> None:
    decisions = [True, False]
    seen: list[ApprovalRequest] = []

    async def decide(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        approved = decisions[min(len(seen) - 1, len(decisions) - 1)]
        return ApprovalResponse(
            request_id=request.request_id,
            approved=approved,
            reason="live allow" if approved else "live deny",
        )

    harness = ClaudeAdapter().create(
        _config(tmp_path, require_tool_approval=True)
    )
    await harness.start(_context(tools=(_tool(),), approvals=decide))
    try:
        prompt = "You MUST call the add tool to compute 4 + 5. Reply with just the number."
        first = await harness.send(HarnessInput(prompt))
        first_terminal = terminal_of(await collect_turn(harness, first.turn_id, timeout=TIMEOUT_S))
        assert first_terminal.phase is TurnPhase.FINISHED
        assert seen and seen[0].tool_name == "add"

        second = await harness.send(HarnessInput(prompt))
        second_events = await collect_turn(harness, second.turn_id, timeout=TIMEOUT_S)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED
        tools = [event.payload for event in second_events if isinstance(event.payload, ToolEvent)]
        assert any(tool.phase is LifecyclePhase.FAILED for tool in tools)
        assert seen[0].tool_name == "add"
    finally:
        await harness.stop()
