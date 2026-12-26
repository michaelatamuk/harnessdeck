"""Fake app-server tests for Codex checkpoints, resume, fork, and deletion."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    ConfigurationError,
    HarnessInput,
    LifecyclePhase,
    ModelSelection,
    ResumePolicy,
    Runtime,
    ToolEvent,
    TurnPhase,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.codex.helpers import (
    add_tool,
    codex_config,
    make_context,
    read_fake_state,
    requests_for,
)


async def _send(harness: Any, prompt: str) -> list[Any]:
    receipt = await harness.send(HarnessInput(prompt))
    return await collect_turn(harness, receipt.turn_id, timeout=20)


async def test_checkpoint_restores_model_and_effort_on_resume(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "codex", codex_config(codex_state_file, model="codex-mini")
    )
    await harness.start(make_context())
    try:
        await harness.set_model(ModelSelection(model="codex-max", effort="high"))
        events = await _send(harness, "remember cobalt")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == harness.native_session_id
        data = dict(checkpoint.data)
        assert data["model"] == "codex-max"
        assert data["effort"] == "high"
        assert data["sandbox"] == "read-only"
        assert data["approval_policy"] == "never"
        assert data["cwd"] == str(Path.cwd().resolve())
        native_id = harness.native_session_id
    finally:
        await harness.stop()

    resumed = Runtime().registry.create(
        "codex", codex_config(codex_state_file, model=None)
    )
    await resumed.start(
        make_context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
    )
    try:
        assert resumed.native_session_id == native_id
        events = await _send(resumed, "recall")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.metadata["model"] == "codex-max"
        assert terminal.result.metadata["effort"] == "high"
    finally:
        await resumed.stop()

    state = read_fake_state(codex_state_file)
    resume_params = requests_for(state, "thread/resume")[-1]["params"]
    assert resume_params["threadId"] == native_id
    assert resume_params["model"] == "codex-max"
    assert "dynamicTools" not in resume_params
    last_turn = requests_for(state, "turn/start")[-1]["params"]
    assert last_turn["model"] == "codex-max"
    assert last_turn["effort"] == "high"


async def test_dynamic_tools_survive_resume(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    first = Runtime().registry.create("codex", codex_config(codex_state_file))
    await first.start(make_context(tools=(add_tool(),)))
    try:
        events = await _send(first, "remember cobalt")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
    finally:
        await first.stop()

    resumed = Runtime().registry.create("codex", codex_config(codex_state_file))
    await resumed.start(
        make_context(
            tools=(add_tool(),),
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        events = await _send(resumed, "Please use the tool to add 6 and 7.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        tools = [e.payload for e in events if isinstance(e.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.COMPLETED,
        ]
        assert tools[1].result == 13
    finally:
        await resumed.stop()

    state = read_fake_state(codex_state_file)
    thread = state["threads"][checkpoint.native_session_id]
    assert thread["dynamicTools"][0]["name"] == "add"
    assert "dynamicTools" not in requests_for(state, "thread/resume")[-1]["params"]
    assert "dynamicTools" not in requests_for(state, "turn/start")[-1]["params"]


async def test_fork_session_links_parent_and_preserves_dynamic_tools(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    first = Runtime().registry.create("codex", codex_config(codex_state_file))
    await first.start(make_context(tools=(add_tool(),)))
    try:
        events = await _send(first, "remember cobalt")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        parent_id = checkpoint.native_session_id
    finally:
        await first.stop()

    fork = Runtime().registry.create(
        "codex", codex_config(codex_state_file, fork_session=True)
    )
    await fork.start(
        make_context(
            tools=(add_tool(),),
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert fork.native_session_id != parent_id
        events = await _send(fork, "Please use the tool to add 2 and 3.")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        tools = [e.payload for e in events if isinstance(e.payload, ToolEvent)]
        assert tools and tools[-1].result == 5
        forked_checkpoint = await fork.export_checkpoint()
        assert forked_checkpoint is not None
        assert forked_checkpoint.native_session_id == fork.native_session_id
        assert forked_checkpoint.data["forked_from"] == parent_id
    finally:
        await fork.stop()

    state = read_fake_state(codex_state_file)
    assert set(state["threads"]) == {parent_id, fork.native_session_id}
    forked_thread = state["threads"][str(fork.native_session_id)]
    assert forked_thread["forkedFromId"] == parent_id
    assert forked_thread["dynamicTools"][0]["name"] == "add"
    fork_params = requests_for(state, "thread/fork")[-1]["params"]
    assert fork_params["threadId"] == parent_id
    assert "dynamicTools" not in fork_params


async def test_provider_mismatch_on_resume_raises_configuration_error(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    first = Runtime().registry.create(
        "codex", codex_config(codex_state_file, model_provider="openai")
    )
    await first.start(make_context())
    try:
        events = await _send(first, "remember cobalt")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
    finally:
        await first.stop()

    mismatched = Runtime().registry.create(
        "codex", codex_config(codex_state_file, model_provider="other-provider")
    )
    try:
        with pytest.raises(ConfigurationError, match="different model provider"):
            await mismatched.start(
                make_context(
                    checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE
                )
            )
    finally:
        await mismatched.stop()


async def test_ephemeral_delete_restarts_process_and_starts_fresh_thread(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "codex", codex_config(codex_state_file, ephemeral=True)
    )
    await harness.start(make_context())
    try:
        old_id = harness.native_session_id
        assert old_id is not None
        events = await _send(harness, "hello ephemeral")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        old_checkpoint = await harness.export_checkpoint()
        assert old_checkpoint is not None
        assert old_checkpoint.native_session_id == old_id

        await harness.delete_session()
        assert await harness.export_checkpoint() is None
        assert harness.native_session_id is not None
        assert harness.native_session_id != old_id

        recovery = await _send(harness, "hello after ephemeral delete")
        terminal = terminal_of(recovery)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        new_checkpoint = await harness.export_checkpoint()
        assert new_checkpoint is not None
        assert new_checkpoint.native_session_id == harness.native_session_id
    finally:
        await harness.stop()

    state = read_fake_state(codex_state_file)
    assert not [
        item for item in state["requests"] if item.get("method") == "thread/delete"
    ]
    methods = [item["method"] for item in state["requests"]]
    assert methods.count("thread/start") == 2
    assert methods.count("initialize") == 2
    assert state["threads"] == {}


async def test_checkpoint_data_never_contains_config_secrets(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    config = codex_config(
        codex_state_file,
        mcp_servers=[
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"Authorization": "Bearer mcp-checkpoint-secret"},
            }
        ],
    )
    config["env"] = {
        **dict(config["env"]),
        "OPENAI_API_KEY": "sk-checkpoint-secret-key",
    }
    harness = Runtime().registry.create("codex", config)
    await harness.start(make_context())
    try:
        events = await _send(harness, "hello secrets")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        rendered = f"{checkpoint.data!r} {checkpoint!r}"
        assert "sk-checkpoint-secret-key" not in rendered
        assert "mcp-checkpoint-secret" not in rendered
        assert set(checkpoint.data) <= {
            "model",
            "effort",
            "model_provider",
            "sandbox",
            "approval_policy",
            "cwd",
            "forked_from",
        }
    finally:
        await harness.stop()
