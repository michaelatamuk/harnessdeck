"""Opt-in live tests for the generic ACP adapter against a real ACP agent.

They run only when ``HARNESSDECK_ACP_LIVE=1`` and an ACP agent command is
configured through ``HARNESSDECK_ACP_LIVE_COMMAND`` (JSON argv array) or
``HARNESSDECK_ACP_LIVE_BIN`` (optionally ``HARNESSDECK_ACP_LIVE_ARGS`` as a
JSON string array). The agent keeps its own native auth. No credentials are
stored in the repository.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.integration.acp.live_helpers import (
    live_available,
    live_config,
    live_context,
    live_enabled,
)

if not live_enabled():
    pytest.skip(
        "set HARNESSDECK_ACP_LIVE=1 (and configure an ACP agent command) to run live tests",
        allow_module_level=True,
    )
if not live_available():
    pytest.skip(
        "set HARNESSDECK_ACP_LIVE_COMMAND (JSON argv) or HARNESSDECK_ACP_LIVE_BIN "
        "(optionally HARNESSDECK_ACP_LIVE_ARGS) to run live tests",
        allow_module_level=True,
    )

from harnessdeck import (
    CheckpointError,
    HarnessInput,
    ResumePolicy,
    Runtime,
    TurnPhase,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of

LIVE_TIMEOUT_S = 180.0


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return workspace


async def test_live_plain_turn_and_metadata(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    harness = Runtime().registry.create("acp", live_config(workspace))
    await harness.start(live_context(workspace))
    try:
        receipt = await harness.send(
            HarnessInput("Reply with exactly the words: harnessdeck acp live ok")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text
        assert "harnessdeck" in terminal.result.final_text.lower()
        assert terminal.result.metadata["session_id"] == harness.native_session_id
        assert terminal.result.metadata["harness"] == "acp"
        thread = await harness.thread_metadata()
        assert thread is not None
        assert thread.native_id == harness.native_session_id
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == harness.native_session_id
    finally:
        await harness.stop()


async def test_live_checkpoint_resume_when_agent_supports_it(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    first = Runtime().registry.create("acp", live_config(workspace))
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

    resumed = Runtime().registry.create("acp", live_config(workspace))
    try:
        await resumed.start(
            live_context(
                workspace, checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE
            )
        )
    except CheckpointError as exc:
        await resumed.stop()
        pytest.skip(f"ACP agent does not support session resume/load: {exc}")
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
    finally:
        await resumed.stop()
