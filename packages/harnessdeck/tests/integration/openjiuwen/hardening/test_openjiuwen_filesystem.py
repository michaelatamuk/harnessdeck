"""Filesystem edge tests for the openJiuwen adapter."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck import (
    CheckpointError,
    HarnessInput,
    HarnessState,
    ResumePolicy,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from harnessdeck.testing import collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for


async def test_long_windows_checkpoint_path_round_trip(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    nested = tmp_path
    while len(str(nested)) < 280:
        nested = nested / ("long-directory-" + "x" * 17)
    nested.mkdir(parents=True, exist_ok=True)
    long_db = str(nested / "checkpoints.db")
    assert len(long_db) > 260

    config = config_for(fake_openai, checkpoint_db_path=long_db)
    first = OpenJiuwenAdapter().create(config)
    await first.start(context_for(agent_id="long-agent", host_session_id="long-host"))
    try:
        receipt = await first.send(HarnessInput("long path first question"))
        terminal = terminal_of(await collect_turn(first, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        native_id = first.native_session_id
    finally:
        await first.stop()

    second = OpenJiuwenAdapter().create(config)
    await second.start(
        context_for(
            agent_id="long-agent",
            host_session_id="long-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert second.native_session_id == native_id
        receipt = await second.send(HarnessInput("long path second question"))
        terminal = terminal_of(await collect_turn(second, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await second.stop()


async def test_read_only_workspace_is_not_written(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    workspace = tmp_path / "read-only-workspace"
    workspace.mkdir()
    marker = workspace / "READONLY.txt"
    marker.write_text("keep", encoding="utf-8")
    os.chmod(workspace, stat.S_IREAD | stat.S_IEXEC)
    try:
        harness = OpenJiuwenAdapter().create(
            config_for(fake_openai, checkpoint_db_path=str(tmp_path / "ro-workspace.db"))
        )
        await harness.start(context_for(workspace=str(workspace)))
        try:
            receipt = await harness.send(HarnessInput("hello read-only workspace"))
            terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
            assert terminal.phase is TurnPhase.FINISHED
            assert sorted(path.name for path in workspace.iterdir()) == ["READONLY.txt"]
        finally:
            await harness.stop()
    finally:
        os.chmod(workspace, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)


async def test_missing_workspace_is_not_created_or_required(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    missing = tmp_path / "missing-workspace"
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, checkpoint_db_path=str(tmp_path / "missing-workspace.db"))
    )
    await harness.start(context_for(workspace=str(missing)))
    try:
        receipt = await harness.send(HarnessInput("hello missing workspace"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        assert not missing.exists()
    finally:
        await harness.stop()


async def test_read_only_checkpoint_store_fails_cleanly(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    db_path = tmp_path / "read-only-checkpoints.db"
    db_path.write_bytes(b"")
    os.chmod(db_path, stat.S_IREAD)
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, checkpoint_db_path=str(db_path)))
    try:
        await harness.start(context_for())
        receipt = await harness.send(HarnessInput("hello with read-only checkpoint store"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code == "openjiuwen_runtime_error"
        assert "readonly" in terminal.result.error.message.lower()
        assert "test-key" not in terminal.result.error.message
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()
        os.chmod(db_path, stat.S_IWRITE | stat.S_IREAD)


async def test_read_only_store_rejects_required_checkpoint_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    db_path = tmp_path / "read-only-required.db"
    db_path.write_bytes(b"")
    os.chmod(db_path, stat.S_IREAD)
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, checkpoint_db_path=str(db_path)))
    try:
        with pytest.raises(CheckpointError):
            await harness.start(
                context_for(
                    agent_id="ro-agent",
                    host_session_id="ro-host",
                    resume_policy=ResumePolicy.REQUIRE,
                )
            )
    finally:
        await harness.stop()
        os.chmod(db_path, stat.S_IWRITE | stat.S_IREAD)
