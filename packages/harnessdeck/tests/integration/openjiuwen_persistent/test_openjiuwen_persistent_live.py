"""Opt-in live tests for the openJiuwen PersistentAgent adapter.

They run only when OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and
OPENJIUWEN_API_BASE are supplied. No credentials are stored in the repository.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    HarnessContext,
    HarnessInput,
    HarnessState,
    ResumePolicy,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen_persistent import OpenJiuwenPersistentAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of

_LIVE_API_KEY = os.getenv("OPENJIUWEN_API_KEY")
_LIVE_API_BASE = os.getenv("OPENJIUWEN_API_BASE")
_LIVE_MODEL = os.getenv("OPENJIUWEN_MODEL_NAME")

if not (_LIVE_API_KEY and _LIVE_API_BASE and _LIVE_MODEL):
    pytest.skip(
        "set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE to run live tests",
        allow_module_level=True,
    )

pytestmark = pytest.mark.asyncio(loop_scope="module")
CONTRACT_TIMEOUT_S = 180.0


def _live_config(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": _LIVE_MODEL,
        "model_provider": os.getenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI"),
        "api_key": _LIVE_API_KEY,
        "api_base": _LIVE_API_BASE,
        "verify_ssl": True,
        "max_iterations": 5,
        "persistent_db_path": str(tmp_path / "persistent-live.db"),
    }
    config.update(overrides)
    return config


def _live_context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_id": "openjiuwen-persistent-live",
        "host_session_id": "openjiuwen-persistent-live-host",
        "agent_name": "openjiuwen-persistent-live-test",
        "workspace": ".",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def test_persistent_live_plain_turn_and_session_memory(tmp_path: Path) -> None:
    system_prompt = (
        "You are a memory test assistant. Remember codewords exactly and repeat them when asked."
    )
    harness = OpenJiuwenPersistentAdapter().create(
        _live_config(tmp_path, system_prompt=system_prompt)
    )
    await harness.start(_live_context(instructions=system_prompt))
    try:
        first = await harness.send(
            HarnessInput("Remember this codeword exactly: COBALT-731. Reply with OK only.")
        )
        first_events = await collect_turn(harness, first.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(first_events, first.turn_id)
        first_terminal = terminal_of(first_events)
        assert first_terminal.phase is TurnPhase.FINISHED, first_terminal.result
        assert first_terminal.result is not None
        assert first_terminal.result.final_text is not None
        assert first_terminal.result.usage.total_tokens > 0

        second = await harness.send(
            HarnessInput("What is the codeword? Reply with the codeword only.")
        )
        second_events = await collect_turn(harness, second.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(second_events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "COBALT-731" in terminal.result.final_text
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_persistent_live_checkpoint_resume_across_instances(tmp_path: Path) -> None:
    system_prompt = (
        "You are a memory test assistant. Remember codewords exactly and repeat them when asked."
    )
    config = _live_config(tmp_path, system_prompt=system_prompt)
    first = OpenJiuwenPersistentAdapter().create(config)
    await first.start(_live_context(instructions=system_prompt))
    try:
        receipt = await first.send(
            HarnessInput("Remember this codeword exactly: SILVER-482. Reply with OK only.")
        )
        first_events = await collect_turn(first, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert terminal_of(first_events).phase is TurnPhase.FINISHED, terminal_of(first_events).result
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
    finally:
        await first.stop()

    second = OpenJiuwenPersistentAdapter().create(config)
    await second.start(
        _live_context(
            instructions=system_prompt,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        receipt = await second.send(
            HarnessInput("What was the codeword? Reply with the codeword only.")
        )
        events = await collect_turn(second, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "SILVER-482" in terminal.result.final_text
    finally:
        await second.stop()
