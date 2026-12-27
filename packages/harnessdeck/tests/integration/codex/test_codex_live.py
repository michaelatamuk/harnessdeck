"""Opt-in live tests for the Codex adapter against a real Codex CLI.

They run only when ``HARNESSDECK_CODEX_LIVE=1`` and Codex is authenticated
(ChatGPT login or API key in its native CODEX_HOME). No credentials are stored
in the repository. Optional env: ``HARNESSDECK_CODEX_BIN``,
``HARNESSDECK_CODEX_LIVE_HOME``, ``HARNESSDECK_CODEX_LIVE_MODEL``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck import HarnessInput, ModelSelection, ResumePolicy, Runtime, TurnPhase
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.codex.live_helpers import (
    live_codex_available,
    live_config,
    live_context,
    live_enabled,
)

if not live_enabled():
    pytest.skip(
        "set HARNESSDECK_CODEX_LIVE=1 (and authenticate Codex) to run live tests",
        allow_module_level=True,
    )
if not live_codex_available():
    pytest.skip(
        "codex CLI not found; put it on PATH or set HARNESSDECK_CODEX_BIN",
        allow_module_level=True,
    )

LIVE_TIMEOUT_S = 180.0


async def test_live_plain_turn_and_metadata(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    harness = Runtime().registry.create("codex", live_config(workspace))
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
    finally:
        await harness.stop()


async def test_live_checkpoint_resume_and_delete(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    first = Runtime().registry.create("codex", live_config(workspace))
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
    finally:
        await first.stop()

    resumed = Runtime().registry.create("codex", live_config(workspace))
    await resumed.start(
        live_context(
            workspace,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert resumed.native_session_id == native_id
        receipt = await resumed.send(
            HarnessInput("What was the codeword? Reply with the codeword only.")
        )
        events = await collect_turn(resumed, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert "COBALT-42" in (terminal.result.final_text or "").upper()
        await resumed.delete_session()
        assert await resumed.export_checkpoint() is None
        assert resumed.native_session_id != native_id
    finally:
        await resumed.stop()


async def test_live_model_discovery_and_selection(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    harness = Runtime().registry.create("codex", live_config(workspace))
    await harness.start(live_context(workspace))
    try:
        options = await harness.list_models()
        assert options
        target = options[0]
        await harness.set_model(ModelSelection(model=target.id))
        receipt = await harness.send(HarnessInput("Reply with exactly: ready"))
        events = await collect_turn(harness, receipt.turn_id, timeout=LIVE_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text
        assert terminal.result.metadata.get("model")
    finally:
        await harness.stop()
