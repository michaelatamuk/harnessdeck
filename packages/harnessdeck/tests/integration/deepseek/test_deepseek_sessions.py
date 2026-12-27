"""Fake runtime tests for DeepSeek checkpoints, resume, and home isolation."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    CheckpointError,
    ConfigurationError,
    HarnessInput,
    ResumePolicy,
    Runtime,
    TurnPhase,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.deepseek.conformance_profile import fake_python_env
from tests.integration.deepseek.helpers import (
    deepseek_config,
    launches,
    make_context,
    read_fake_state,
    requests_for,
)

_REMEMBER = "Remember this codeword exactly: COBALT-42. Reply with OK only."
_RECALL = "What was the codeword? Reply with the codeword only."


async def _send(harness: Any, prompt: str) -> list[Any]:
    receipt = await harness.send(HarnessInput(prompt))
    return await collect_turn(harness, receipt.turn_id, timeout=20)


async def _first_cycle(state_file: Path, **config_overrides: Any) -> tuple[Any, str]:
    config = deepseek_config(
        state_file,
        model="deepseek-v4-flash",
        reasoning_effort="high",
        max_tokens=1024,
        api_key="sk-checkpoint-secret",
        **config_overrides,
    )
    first = Runtime().registry.create("deepseek", config)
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


async def test_checkpoint_round_trip_restores_route_and_history(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    checkpoint, native_id = await _first_cycle(deepseek_state_file)
    assert checkpoint.native_session_id == native_id
    data = dict(checkpoint.data)
    assert data == {
        "dsh_home": checkpoint.data["dsh_home"],
        "profile": "sdk",
        "provider": "deepseek-official",
        "model": "deepseek-v4-flash",
        "reasoning_effort": "high",
        "max_tokens": 1024,
        "cwd": data["cwd"],
    }
    assert Path(str(data["dsh_home"])).is_dir()
    assert "api_key" not in data
    assert "sk-checkpoint-secret" not in repr(data)

    # Unset config route fields inherit the saved checkpoint route.
    resumed = Runtime().registry.create(
        "deepseek",
        deepseek_config(deepseek_state_file, model=None, reasoning_effort=None, max_tokens=None),
    )
    await resumed.start(
        make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
    )
    try:
        assert resumed.native_session_id == native_id
        events = await _send(resumed, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "COBALT-42"
        assert terminal.result.metadata["model"] == "deepseek-v4-flash"
        assert terminal.result.metadata["effort"] == "high"
        assert terminal.result.metadata["session_id"] == native_id

        state = read_fake_state(deepseek_state_file)
        assert requests_for(state, "session/resume")[-1]["params"] == {
            "sessionId": native_id
        }
        init = requests_for(state, "initialize")[-1]["params"]
        assert init["provider"] == "deepseek-official"
        assert init["model"] == "deepseek-v4-flash"
        assert init["reasoningEffort"] == "high"
        assert init["maxTokens"] == 1024
        session = state["sessions"][str(native_id)]
        assert session["turns"] == 2
        assert len(session["prompts"]) == 2
    finally:
        await resumed.stop()

    # Explicit config route fields win over the checkpoint route.
    overridden = Runtime().registry.create(
        "deepseek",
        deepseek_config(
            deepseek_state_file,
            model="deepseek-v4-pro",
            reasoning_effort="low",
            max_tokens=256,
        ),
    )
    await overridden.start(
        make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
    )
    try:
        assert overridden.native_session_id == native_id
        events = await _send(overridden, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "COBALT-42"
        assert terminal.result.metadata["model"] == "deepseek-v4-pro"
        assert terminal.result.metadata["effort"] == "low"
        state = read_fake_state(deepseek_state_file)
        init = requests_for(state, "initialize")[-1]["params"]
        assert init["model"] == "deepseek-v4-pro"
        assert init["reasoningEffort"] == "low"
        assert init["maxTokens"] == 256
    finally:
        await overridden.stop()


async def test_new_policy_ignores_checkpoint_and_if_available_falls_back(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    checkpoint, native_id = await _first_cycle(deepseek_state_file)

    fresh = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    await fresh.start(make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.NEW))
    try:
        assert fresh.native_session_id
        assert fresh.native_session_id != native_id
        events = await _send(fresh, _RECALL)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "unknown"
        state = read_fake_state(deepseek_state_file)
        assert str(fresh.native_session_id) in state["sessions"]
        assert len(requests_for(state, "session/resume")) == 0
    finally:
        await fresh.stop()

    unknown_checkpoint = replace(
        checkpoint, native_session_id="00000000-0000-0000-0000-000000000000"
    )
    optional = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    await optional.start(
        make_context(checkpoint=unknown_checkpoint, resume_policy=ResumePolicy.IF_AVAILABLE)
    )
    try:
        assert optional.native_session_id
        assert optional.native_session_id != "00000000-0000-0000-0000-000000000000"
        events = await _send(optional, "hello after fallback")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        state = read_fake_state(deepseek_state_file)
        assert requests_for(state, "session/resume")[-1]["params"] == {
            "sessionId": "00000000-0000-0000-0000-000000000000"
        }
    finally:
        await optional.stop()

    required = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    try:
        with pytest.raises(CheckpointError, match="not available"):
            await required.start(
                make_context(
                    checkpoint=replace(
                        checkpoint,
                        native_session_id="11111111-1111-1111-1111-111111111111",
                    ),
                    resume_policy=ResumePolicy.REQUIRE,
                )
            )
    finally:
        await required.stop()
    state = read_fake_state(deepseek_state_file)
    assert requests_for(state, "session/resume")[-1]["params"] == {
        "sessionId": "11111111-1111-1111-1111-111111111111"
    }
    assert "11111111-1111-1111-1111-111111111111" not in state["sessions"]


async def test_checkpoint_identity_mismatch_is_rejected(
    deepseek_fake_launcher: None, deepseek_state_file: Path, tmp_path: Path
) -> None:
    checkpoint, _native_id = await _first_cycle(deepseek_state_file)

    other_home = replace(
        checkpoint,
        data={**dict(checkpoint.data), "dsh_home": str((tmp_path / "other-home").resolve())},
    )
    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    try:
        with pytest.raises(ConfigurationError, match="dsh_home"):
            await harness.start(
                make_context(checkpoint=other_home, resume_policy=ResumePolicy.REQUIRE)
            )
    finally:
        await harness.stop()

    other_profile = replace(
        checkpoint,
        data={**dict(checkpoint.data), "profile": "sdk-minimal"},
    )
    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    try:
        with pytest.raises(ConfigurationError, match="profile"):
            await harness.start(
                make_context(checkpoint=other_profile, resume_policy=ResumePolicy.REQUIRE)
            )
    finally:
        await harness.stop()


async def test_dsh_home_must_be_explicit_and_can_come_from_env(
    deepseek_fake_launcher: None,
    deepseek_state_file: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DSH_HOME", raising=False)
    base_config = deepseek_config(deepseek_state_file)
    base_config.pop("dsh_home")

    missing = Runtime().registry.create("deepseek", base_config)
    try:
        with pytest.raises(ConfigurationError, match="explicit dsh_home"):
            await missing.start(make_context())
    finally:
        await missing.stop()

    context_home = tmp_path / "context-home"
    from_context = Runtime().registry.create("deepseek", base_config)
    await from_context.start(make_context(env={"DSH_HOME": str(context_home)}))
    try:
        assert context_home.is_dir()
        state = read_fake_state(deepseek_state_file)
        assert launches(state)[-1]["dsh_home"] == str(context_home.resolve())
    finally:
        await from_context.stop()

    config_home = tmp_path / "config-home"
    with_config_home = dict(base_config)
    with_config_home["env"] = {
        **fake_python_env(deepseek_state_file),
        "DSH_HOME": str(config_home),
    }
    from_config = Runtime().registry.create("deepseek", with_config_home)
    await from_config.start(make_context())
    try:
        assert config_home.is_dir()
        state = read_fake_state(deepseek_state_file)
        assert launches(state)[-1]["dsh_home"] == str(config_home.resolve())
    finally:
        await from_config.stop()
