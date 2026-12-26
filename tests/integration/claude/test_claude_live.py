"""Opt-in live tests for the Claude Agent SDK adapter.

They run only when ``HARNESSDECK_CLAUDE_LIVE=1`` and Claude Code is
authenticated (CLI login or ANTHROPIC_API_KEY); skipped otherwise. No
credentials are stored in the repository.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

pytest.importorskip("claude_agent_sdk")

from harnessdeck import (
    HarnessContext,
    HarnessInput,
    HostTool,
    ResumePolicy,
    TurnPhase,
)
from harnessdeck.harnesses.claude import ClaudeAdapter
from harnessdeck.testing import collect_turn, terminal_of

if os.getenv("HARNESSDECK_CLAUDE_LIVE", "").strip().lower() not in {"1", "true", "yes"}:
    pytest.skip(
        "set HARNESSDECK_CLAUDE_LIVE=1 (and authenticate Claude Code) to run live tests",
        allow_module_level=True,
    )

CONTRACT_TIMEOUT_S = 180.0


def _context(**overrides: object) -> HarnessContext:
    values: dict[str, object] = {
        "agent_name": "claude-live",
        "instructions": "Be brief and use tools when explicitly asked.",
    }
    values.update(overrides)
    return HarnessContext(**values)  # type: ignore[arg-type]


def _config(cwd: Path, **overrides: object) -> dict[str, object]:
    model = os.getenv("CLAUDE_LIVE_MODEL", "").strip()
    config: dict[str, object] = {
        "cwd": str(cwd),
        "setting_sources": [],
        "max_turns": 5,
    }
    if model:
        config["model"] = model
    config.update(overrides)
    return config


async def test_claude_live_text_tool_follow_up_and_delete(tmp_path: Path) -> None:
    calls: list[tuple[int, int]] = []

    async def add(a: int, b: int) -> int:
        calls.append((a, b))
        return a + b

    tool = HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
        handler=add,
    )
    harness = ClaudeAdapter().create(_config(tmp_path))
    await harness.start(_context(tools=(tool,)))
    try:
        plain = await harness.send(HarnessInput("Reply with exactly: LIVE-OK"))
        plain_terminal = terminal_of(
            await collect_turn(harness, plain.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert plain_terminal.phase is TurnPhase.FINISHED
        assert plain_terminal.result is not None and "LIVE-OK" in (plain_terminal.result.final_text or "")

        tool_turn = await harness.send(
            HarnessInput("Use the add tool to compute 4 + 5. Reply with just the number.")
        )
        tool_terminal = terminal_of(
            await collect_turn(harness, tool_turn.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert tool_terminal.phase is TurnPhase.FINISHED
        assert calls == [(4, 5)]

        follow_up = await harness.send(HarnessInput("What number did I ask you to compute?"))
        follow_terminal = terminal_of(
            await collect_turn(harness, follow_up.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert follow_terminal.phase is TurnPhase.FINISHED
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        old_session = harness.native_session_id
        assert old_session is not None
        await harness.delete_session()
        assert harness.native_session_id != old_session
        assert await harness.export_checkpoint() is None
    finally:
        await harness.stop()


async def test_claude_live_resume(tmp_path: Path) -> None:
    config = _config(tmp_path)
    first = ClaudeAdapter().create(config)
    await first.start(_context(agent_id="claude-live-agent", host_session_id="claude-live-host"))
    try:
        receipt = await first.send(
            HarnessInput("Remember this codeword exactly: COBALT-LIVE. Reply OK.")
        )
        assert terminal_of(
            await collect_turn(first, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        ).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        native_id = first.native_session_id
    finally:
        await first.stop()

    second = ClaudeAdapter().create(config)
    await second.start(
        _context(
            agent_id="claude-live-agent",
            host_session_id="claude-live-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert second.native_session_id == native_id
        receipt = await second.send(HarnessInput("What was the codeword? Reply with it only."))
        terminal = terminal_of(
            await collect_turn(second, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert "COBALT-LIVE" in (terminal.result.final_text or "")
    finally:
        await second.stop()

    forked = ClaudeAdapter().create({**config, "fork_session": True})
    await forked.start(
        _context(
            agent_id="claude-live-agent",
            host_session_id="claude-live-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert forked.native_session_id != native_id
        receipt = await forked.send(HarnessInput("Reply with exactly: FORK-OK"))
        terminal = terminal_of(
            await collect_turn(forked, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await forked.stop()
        await asyncio.sleep(0)
