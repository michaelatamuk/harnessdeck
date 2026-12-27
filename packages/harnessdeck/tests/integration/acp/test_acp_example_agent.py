"""End-to-end test of the runnable minimal ACP agent template."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from harnessdeck import (
    CheckpointError,
    HarnessInput,
    ResumePolicy,
    Runtime,
    TurnPhase,
    UnsupportedCapabilityError,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.acp.helpers import make_context

REPO_ROOT = Path(__file__).resolve().parents[3]
MINIMAL_AGENT = REPO_ROOT / "examples" / "acp" / "minimal_agent.py"


def _config() -> dict[str, object]:
    return {
        "acp_command": (sys.executable, str(MINIMAL_AGENT)),
        "request_timeout_s": 10.0,
        "cancel_grace_s": 2.0,
        "close_timeout_s": 2.0,
    }


async def test_minimal_agent_plain_turn_usage_and_no_resume() -> None:
    harness = Runtime().registry.create("acp", _config())
    await harness.start(make_context(instructions="Minimal instructions."))
    try:
        metadata = await harness.thread_metadata()
        assert metadata is not None
        assert metadata.extra["agent"]["name"] == "harnessdeck-minimal-acp-agent"
        receipt = await harness.send(HarnessInput("hello acp"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        text = terminal.result.final_text or ""
        assert text.startswith("Hello from the minimal ACP agent:")
        assert "hello acp" in text
        assert terminal.result.usage.total_tokens > 0
        assert terminal.result.metadata["stop_reason"] == "end_turn"
        assert terminal.result.metadata["context_size"] == 4096
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        with pytest.raises(UnsupportedCapabilityError, match="sessionCapabilities"):
            await harness.delete_session()
    finally:
        await harness.stop()

    resumed = Runtime().registry.create("acp", _config())
    try:
        with pytest.raises(CheckpointError, match="does not advertise"):
            await resumed.start(
                make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
            )
    finally:
        await resumed.stop()
