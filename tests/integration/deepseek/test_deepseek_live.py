"""Opt-in live tests for the DeepSeek Harness adapter against the real DSH runtime.

They run only when ``HARNESSDECK_DEEPSEEK_LIVE=1``, the optional
``deepseek-harness-sdk`` extra is installed, and a DeepSeek-compatible
credential is available (``DEEPSEEK_API_KEY`` or an explicit
``HARNESSDECK_DEEPSEEK_LIVE_DSH_HOME``). No credentials are stored in the
repository. Optional env: ``HARNESSDECK_DEEPSEEK_LIVE_DSH_HOME``,
``HARNESSDECK_DEEPSEEK_LIVE_MODEL``, ``HARNESSDECK_DEEPSEEK_LIVE_PROVIDER``,
``HARNESSDECK_DEEPSEEK_LIVE_EFFORT``, ``HARNESSDECK_DEEPSEEK_LIVE_PROFILE``,
``HARNESSDECK_DEEPSEEK_LIVE_BIN``, ``HARNESSDECK_DEEPSEEK_LIVE_BASE_URL``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.integration.deepseek.live_helpers import (
    live_available,
    live_config,
    live_context,
    live_enabled,
    live_home,
)

if not live_enabled():
    pytest.skip(
        "set HARNESSDECK_DEEPSEEK_LIVE=1 (and provide DeepSeek credentials) to run live tests",
        allow_module_level=True,
    )
if not live_available():
    pytest.skip(
        "deepseek-harness-sdk is not installed, or no DEEPSEEK_API_KEY / "
        "HARNESSDECK_DEEPSEEK_LIVE_DSH_HOME was provided",
        allow_module_level=True,
    )

from harnessdeck import HarnessInput, ResumePolicy, Runtime, TurnPhase
from harnessdeck.testing.assertions import collect_turn, terminal_of

LIVE_TIMEOUT_S = 180.0


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return workspace


async def test_live_plain_turn_and_metadata(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    home = live_home(workspace)
    harness = Runtime().registry.create("deepseek", live_config(workspace, home))
    await harness.start(live_context(workspace))
    try:
        receipt = await harness.send(
            HarnessInput("Reply with exactly the words: harnessdeck live ok")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text
        assert "harnessdeck" in terminal.result.final_text.lower()
        assert terminal.result.usage.total_tokens > 0
        assert terminal.result.metadata.get("model")
        assert terminal.result.metadata.get("provider")
        assert terminal.result.metadata["session_id"] == harness.native_session_id
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == harness.native_session_id
        assert checkpoint.data["dsh_home"] == str(home.resolve())
    finally:
        await harness.stop()


async def test_live_checkpoint_resume_recalls_history(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    home = live_home(workspace)
    first = Runtime().registry.create("deepseek", live_config(workspace, home))
    await first.start(live_context(workspace))
    try:
        receipt = await first.send(
            HarnessInput("Remember this codeword exactly: COBALT-42. Reply with OK only.")
        )
        events = await collect_turn(first, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        native_id = first.native_session_id
        assert native_id
    finally:
        await first.stop()

    resumed = Runtime().registry.create("deepseek", live_config(workspace, home))
    await resumed.start(
        live_context(workspace, checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
    )
    try:
        assert resumed.native_session_id == native_id
        recall = await resumed.send(
            HarnessInput("What was the codeword? Reply with the codeword only.")
        )
        recall_events = await collect_turn(resumed, recall.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(recall_events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert "COBALT-42" in (terminal.result.final_text or "")
        assert terminal.result.metadata["session_id"] == native_id
    finally:
        await resumed.stop()
