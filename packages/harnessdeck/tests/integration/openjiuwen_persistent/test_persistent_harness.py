"""Integration tests for the openJiuwen PersistentAgent adapter over a fake model server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    ConfigurationError,
    HarnessContext,
    HarnessInput,
    ResumePolicy,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen_persistent import OpenJiuwenPersistentAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer


@pytest.fixture
def fake_openai():
    with FakeOpenAIServer() as server:
        yield server


def _config(server: FakeOpenAIServer, tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": server.base_url,
        "verify_ssl": False,
        "max_iterations": 4,
        "persistent_db_path": str(tmp_path / "persistent.db"),
    }
    config.update(overrides)
    return config


def _context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_id": "persistent-test-agent",
        "host_session_id": "persistent-test-host",
        "workspace": ".",
        "instructions": "You are a test agent for HarnessDeck PersistentAgent.",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def test_persistent_plain_turn_multi_turn_and_checkpoint_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    config = _config(fake_openai, tmp_path)
    first = OpenJiuwenPersistentAdapter().create(config)
    await first.start(_context())
    try:
        receipt = await first.send(HarnessInput("hello conformance"))
        events = await collect_turn(first, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.metadata["harness"] == "openjiuwen-persistent"
        assert terminal.result.usage.total_tokens == 8

        second = await first.send(HarnessInput("second question unique-pa"))
        second_events = await collect_turn(first, second.turn_id, timeout=20)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED
        assert len(fake_openai.state.requests) >= 2
        rendered = " ".join(
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "hello conformance" in rendered
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == first.native_session_id
        assert checkpoint.data["persistent_state_store"] == (
            "harnessdeck.openjiuwen.persistent.sqlite"
        )
        assert checkpoint.data["persistent_state_fingerprint"]
        session_id = first.native_session_id
    finally:
        await first.stop()

    resumed = OpenJiuwenPersistentAdapter().create(config)
    await resumed.start(
        _context(
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert resumed.native_session_id == session_id
        third = await resumed.send(HarnessInput("third question after restart"))
        third_events = await collect_turn(resumed, third.turn_id, timeout=20)
        assert terminal_of(third_events).phase is TurnPhase.FINISHED
        rendered = " ".join(
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "hello conformance" in rendered
        await resumed.delete_session()
        assert resumed.native_session_id != session_id
    finally:
        await resumed.stop()


async def test_persistent_rejects_unsupported_tool_configuration(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, require_tool_approval=True)
    )
    with pytest.raises(ConfigurationError, match="does not support"):
        await harness.start(_context())
    await harness.stop()
