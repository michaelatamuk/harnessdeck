"""Fake ACP agent tests for checkpoints, resume/load, identity, and deletion."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    CheckpointError,
    ConfigurationError,
    HarnessInput,
    HarnessState,
    ResumePolicy,
    Runtime,
    TurnPhase,
    UnsupportedCapabilityError,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.acp.helpers import (
    acp_config,
    make_context,
    read_fake_state,
    requests_for,
)

_REMEMBER = "Remember this codeword exactly: COBALT-42. Reply with OK only."
_RECALL = "What was the codeword? Reply with the codeword only."


async def _send(harness: Any, prompt: str) -> list[Any]:
    receipt = await harness.send(HarnessInput(prompt))
    return await collect_turn(harness, receipt.turn_id, timeout=20)


async def _first_cycle(state_file: Path) -> tuple[Any, str]:
    first = Runtime().registry.create("acp", acp_config(state_file))
    await first.start(make_context())
    try:
        events = await _send(first, _REMEMBER)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        native_id = first.native_session_id
        assert native_id
    finally:
        await first.stop()
    return checkpoint, native_id


async def test_checkpoint_resume_prefers_session_resume(
    acp_state_file: Path,
) -> None:
    checkpoint, native_id = await _first_cycle(acp_state_file)
    assert checkpoint.native_session_id == native_id
    assert set(checkpoint.data) == {
        "protocol_version",
        "cwd",
        "agent_name",
        "agent_title",
        "agent_version",
    }
    assert checkpoint.data["protocol_version"] == 1
    assert checkpoint.data["agent_name"] == "acp-fake-agent"

    resumed = Runtime().registry.create("acp", acp_config(acp_state_file))
    await resumed.start(make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE))
    try:
        assert resumed.native_session_id == native_id
        events = await _send(resumed, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "COBALT-42"
        assert terminal.result.metadata["session_id"] == native_id
        state = read_fake_state(acp_state_file)
        resume_requests = requests_for(state, "session/resume")
        assert resume_requests[-1]["params"]["sessionId"] == native_id
        assert resume_requests[-1]["params"]["cwd"] == str(Path.cwd().resolve())
        assert requests_for(state, "session/load") == []
    finally:
        await resumed.stop()


async def test_checkpoint_resume_uses_session_load_when_resume_unsupported(
    acp_state_file: Path,
) -> None:
    checkpoint, native_id = await _first_cycle(acp_state_file)
    loaded = Runtime().registry.create(
        "acp",
        acp_config(acp_state_file, env={"HARNESSDECK_FAKE_ACP_PROFILE": "load"}),
    )
    await loaded.start(make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE))
    try:
        assert loaded.native_session_id == native_id
        events = await _send(loaded, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "COBALT-42"
        state = read_fake_state(acp_state_file)
        assert requests_for(state, "session/resume") == []
        assert requests_for(state, "session/load")[-1]["params"]["sessionId"] == native_id
    finally:
        await loaded.stop()


async def test_minimal_agent_checkpoint_policies_and_unknown_session(
    acp_state_file: Path,
) -> None:
    checkpoint, native_id = await _first_cycle(acp_state_file)
    minimal_config = acp_config(
        acp_state_file, env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"}
    )

    required = Runtime().registry.create("acp", minimal_config)
    try:
        with pytest.raises(CheckpointError, match="does not advertise"):
            await required.start(
                make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
            )
    finally:
        await required.stop()

    optional = Runtime().registry.create("acp", minimal_config)
    await optional.start(
        make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.IF_AVAILABLE)
    )
    try:
        assert optional.native_session_id
        assert optional.native_session_id != native_id
        events = await _send(optional, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "unknown"
        state = read_fake_state(acp_state_file)
        assert requests_for(state, "session/resume") == []
        assert requests_for(state, "session/load") == []
    finally:
        await optional.stop()

    fresh = Runtime().registry.create("acp", acp_config(acp_state_file))
    await fresh.start(make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.NEW))
    try:
        assert fresh.native_session_id
        assert fresh.native_session_id != native_id
        events = await _send(fresh, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "unknown"
        state = read_fake_state(acp_state_file)
        assert requests_for(state, "session/resume") == []
    finally:
        await fresh.stop()

    unknown_checkpoint = replace(
        checkpoint, native_session_id="00000000-0000-0000-0000-000000000000"
    )
    unknown_required = Runtime().registry.create("acp", acp_config(acp_state_file))
    try:
        with pytest.raises(CheckpointError, match="not available"):
            await unknown_required.start(
                make_context(
                    checkpoint=unknown_checkpoint, resume_policy=ResumePolicy.REQUIRE
                )
            )
    finally:
        await unknown_required.stop()

    unknown_optional = Runtime().registry.create("acp", acp_config(acp_state_file))
    await unknown_optional.start(
        make_context(
            checkpoint=unknown_checkpoint, resume_policy=ResumePolicy.IF_AVAILABLE
        )
    )
    try:
        assert unknown_optional.native_session_id
        assert unknown_optional.native_session_id != "00000000-0000-0000-0000-000000000000"
        events = await _send(unknown_optional, "hello after fallback")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        state = read_fake_state(acp_state_file)
        assert requests_for(state, "session/resume")[-1]["params"]["sessionId"] == (
            "00000000-0000-0000-0000-000000000000"
        )
    finally:
        await unknown_optional.stop()


async def test_checkpoint_identity_mismatch_is_rejected(
    acp_state_file: Path, tmp_path: Path
) -> None:
    checkpoint, _native_id = await _first_cycle(acp_state_file)
    other_workspace = tmp_path / "other"
    other_workspace.mkdir()

    wrong_cwd = Runtime().registry.create(
        "acp", acp_config(acp_state_file, cwd=str(other_workspace))
    )
    try:
        with pytest.raises(ConfigurationError, match="different cwd"):
            await wrong_cwd.start(
                make_context(
                    workspace=str(other_workspace),
                    checkpoint=checkpoint,
                    resume_policy=ResumePolicy.REQUIRE,
                )
            )
    finally:
        await wrong_cwd.stop()

    wrong_agent_checkpoint = replace(
        checkpoint,
        data={**dict(checkpoint.data), "agent_name": "some-other-agent"},
    )
    wrong_agent = Runtime().registry.create("acp", acp_config(acp_state_file))
    try:
        with pytest.raises(ConfigurationError, match="different agent"):
            await wrong_agent.start(
                make_context(
                    checkpoint=wrong_agent_checkpoint,
                    resume_policy=ResumePolicy.REQUIRE,
                )
            )
    finally:
        await wrong_agent.stop()

    wrong_protocol_checkpoint = replace(
        checkpoint,
        data={**dict(checkpoint.data), "protocol_version": 99},
    )
    wrong_protocol = Runtime().registry.create("acp", acp_config(acp_state_file))
    try:
        with pytest.raises(ConfigurationError, match="protocol_version"):
            await wrong_protocol.start(
                make_context(
                    checkpoint=wrong_protocol_checkpoint,
                    resume_policy=ResumePolicy.REQUIRE,
                )
            )
    finally:
        await wrong_protocol.stop()


async def test_delete_session_replaces_session_and_invalidates_checkpoint(
    acp_state_file: Path,
) -> None:
    checkpoint, native_id = await _first_cycle(acp_state_file)
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE))
    try:
        await harness.delete_session()
        assert await harness.export_checkpoint() is None
        assert harness.native_session_id
        assert harness.native_session_id != native_id
        assert harness.state is HarnessState.IDLE
        state = read_fake_state(acp_state_file)
        assert native_id not in state["sessions"]
        assert str(harness.native_session_id) in state["sessions"]
        assert requests_for(state, "session/delete")[-1]["params"] == {"sessionId": native_id}
        events = await _send(harness, "hello after delete")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        new_checkpoint = await harness.export_checkpoint()
        assert new_checkpoint is not None
        assert new_checkpoint.native_session_id == harness.native_session_id
    finally:
        await harness.stop()

    stale = Runtime().registry.create("acp", acp_config(acp_state_file))
    try:
        with pytest.raises(CheckpointError, match="not available"):
            await stale.start(
                make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
            )
    finally:
        await stale.stop()


async def test_delete_session_without_agent_capability_fails_loudly(
    acp_state_file: Path,
) -> None:
    harness = Runtime().registry.create(
        "acp",
        acp_config(acp_state_file, env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"}),
    )
    await harness.start(make_context())
    try:
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        with pytest.raises(UnsupportedCapabilityError, match=r"sessionCapabilities\.delete"):
            await harness.delete_session()
        assert await harness.export_checkpoint() is not None
        events = await _send(harness, "hello still works")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()
