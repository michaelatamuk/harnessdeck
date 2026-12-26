from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck import (
    CheckpointError,
    ConfigurationError,
    HarnessInput,
    ModelSelection,
    ResumePolicy,
    TurnPhase,
)
from harnessdeck.harnesses.claude import ClaudeAdapter
from harnessdeck.testing import collect_turn, terminal_of
from tests.integration.claude.helpers import make_context
from tests.integration.fixtures.claude_fake import FakeClaudeState


async def test_resume_fork_delete_and_model_selection(
    fake_claude: FakeClaudeState, tmp_path: Path
) -> None:
    config = {
        "model": "claude-sonnet-5",
        "models": [
            {"id": "claude-sonnet-5", "efforts": ["low", "high", "max"]},
            {"id": "claude-opus-5", "efforts": ["low", "high", "max"]},
        ],
        "claude_config_dir": str(tmp_path / "home"),
    }
    first = ClaudeAdapter().create(config)
    await first.start(make_context(agent_id="agent-1", host_session_id="host-1"))
    try:
        receipt = await first.send(HarnessInput("remember cobalt"))
        assert terminal_of(await collect_turn(first, receipt.turn_id, timeout=10)).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        old_session = first.native_session_id
        assert old_session and old_session in fake_claude.sessions
        assert checkpoint.data["model"] == "claude-sonnet-5"
    finally:
        await first.stop()

    resumed = ClaudeAdapter().create(config)
    await resumed.start(
        make_context(
            agent_id="agent-1",
            host_session_id="host-1",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert resumed.native_session_id == old_session
        assert fake_claude.options[-1].resume == old_session
        receipt = await resumed.send(HarnessInput("recall"))
        recall_events = await collect_turn(resumed, receipt.turn_id, timeout=10)
        assert terminal_of(recall_events).phase is TurnPhase.FINISHED
    finally:
        await resumed.stop()

    forked = ClaudeAdapter().create({**config, "fork_session": True})
    await forked.start(
        make_context(
            agent_id="agent-1",
            host_session_id="host-1",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert forked.native_session_id != old_session
        options = fake_claude.options[-1]
        assert options.resume == old_session
        assert options.fork_session is True
        assert options.session_id == forked.native_session_id
        assert forked.native_session_id in fake_claude.sessions
    finally:
        await forked.stop()

    unknown = checkpoint.__class__(
        harness=checkpoint.harness,
        harness_version=checkpoint.harness_version,
        agent_id=checkpoint.agent_id,
        host_session_id=checkpoint.host_session_id,
        native_session_id="00000000-0000-0000-0000-000000000000",
        sequence=checkpoint.sequence,
        data=checkpoint.data,
    )
    required = ClaudeAdapter().create(config)
    with pytest.raises(CheckpointError):
        await required.start(
            make_context(
                agent_id="agent-1",
                host_session_id="host-1",
                checkpoint=unknown,
                resume_policy=ResumePolicy.REQUIRE,
            )
        )
    await required.stop()

    optional = ClaudeAdapter().create(config)
    await optional.start(
        make_context(
            agent_id="agent-1",
            host_session_id="host-1",
            checkpoint=unknown,
            resume_policy=ResumePolicy.IF_AVAILABLE,
        )
    )
    try:
        assert optional.native_session_id != unknown.native_session_id
    finally:
        await optional.stop()

    deleting = ClaudeAdapter().create(config)
    await deleting.start(make_context(agent_id="delete-1", host_session_id="delete-host"))
    try:
        receipt = await deleting.send(HarnessInput("hello before delete"))
        before_events = await collect_turn(deleting, receipt.turn_id, timeout=10)
        assert terminal_of(before_events).phase is TurnPhase.FINISHED
        old = deleting.native_session_id
        assert old is not None
        await deleting.delete_session()
        assert old in fake_claude.deleted_sessions
        assert deleting.native_session_id and deleting.native_session_id != old
        assert await deleting.export_checkpoint() is None
        receipt = await deleting.send(HarnessInput("hello after delete"))
        terminal = terminal_of(await collect_turn(deleting, receipt.turn_id, timeout=10))
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "Hello from fake!"
    finally:
        await deleting.stop()

    models = ClaudeAdapter().create(config)
    await models.start(make_context())
    try:
        options = await models.list_models()
        assert [option.id for option in options] == ["claude-sonnet-5", "claude-opus-5"]
        await models.set_model(ModelSelection(model="claude-opus-5"))
        receipt = await models.send(HarnessInput("hello after switch"))
        terminal = terminal_of(await collect_turn(models, receipt.turn_id, timeout=10))
        assert terminal.result is not None
        assert terminal.result.metadata["model"] == "claude-opus-5"
        assert fake_claude.model_changes == ["claude-opus-5"]

        await models.set_model(ModelSelection(effort="high"))
        effort_turn = await models.send(HarnessInput("hello with high effort"))
        effort_terminal = terminal_of(
            await collect_turn(models, effort_turn.turn_id, timeout=10)
        )
        assert effort_terminal.result is not None
        assert effort_terminal.result.metadata["effort"] == "high"
        assert fake_claude.options[-1].effort == "high"
        with pytest.raises(ConfigurationError, match="unknown effort"):
            await models.set_model(ModelSelection(effort="extreme"))
        with pytest.raises(ConfigurationError, match="unknown claude model"):
            await models.set_model(ModelSelection(model="missing"))
    finally:
        await models.stop()

    fork_without_resume = ClaudeAdapter().create({**config, "fork_session": True})
    with pytest.raises(ConfigurationError, match="fork_session requires"):
        await fork_without_resume.start(make_context())
    await fork_without_resume.stop()


async def test_list_models_uses_claude_server_info_when_available(
    fake_claude: FakeClaudeState,
) -> None:
    fake_claude.server_info = {
        "models": [
            {
                "value": "default",
                "resolvedModel": "claude-opus-5-6",
                "displayName": "Default (recommended)",
                "supportedEffortLevels": ["low", "medium", "high"],
            },
            {
                "value": "opus",
                "resolvedModel": "claude-opus-5-6",
                "displayName": "Opus",
                "supportedEffortLevels": ["low", "medium", "high"],
            },
            {
                "value": "sonnet",
                "resolvedModel": "claude-sonnet-5-6",
                "displayName": "Sonnet",
                "supportedEffortLevels": ["low", "high"],
            },
        ]
    }
    harness = ClaudeAdapter().create({})
    await harness.start(make_context())
    try:
        options = await harness.list_models()
        assert [option.id for option in options] == [
            "claude-opus-5-6",
            "claude-sonnet-5-6",
        ]
        assert options[0].display_name == "Opus"
        assert options[0].efforts == ("low", "medium", "high")
        assert options[1].efforts == ("low", "high")
        # Effort-only selection resolves the discovered default model.
        await harness.set_model(ModelSelection(effort="medium"))
        assert harness.current_model == "claude-opus-5-6"
        first = await harness.send(HarnessInput("hello after effort switch"))
        first_events = await collect_turn(harness, first.turn_id, timeout=10)
        assert terminal_of(first_events).phase is TurnPhase.FINISHED
        assert fake_claude.options[-1].model == "claude-opus-5-6"
        assert fake_claude.options[-1].effort == "medium"
        await harness.set_model(
            ModelSelection(model="claude-sonnet-5-6", effort="high")
        )
        second = await harness.send(HarnessInput("hello after model switch"))
        second_events = await collect_turn(harness, second.turn_id, timeout=10)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED
        assert fake_claude.options[-1].model == "claude-sonnet-5-6"
        assert fake_claude.options[-1].effort == "high"
        with pytest.raises(ConfigurationError, match="unknown effort"):
            await harness.set_model(ModelSelection(effort="max"))
        with pytest.raises(ConfigurationError, match="unknown claude model"):
            await harness.set_model(ModelSelection(model="missing"))
    finally:
        await harness.stop()


async def test_checkpoint_restores_model_and_effort_when_config_is_silent(
    fake_claude: FakeClaudeState, tmp_path: Path
) -> None:
    config = {
        "model": "claude-sonnet-5",
        "models": [
            {"id": "claude-sonnet-5", "efforts": ["low", "high", "max"]},
            {"id": "claude-opus-5", "efforts": ["low", "high", "max"]},
        ],
        "claude_config_dir": str(tmp_path / "home"),
    }
    context_values = {"agent_id": "restore-agent", "host_session_id": "restore-host"}
    first = ClaudeAdapter().create(config)
    await first.start(make_context(**context_values))
    try:
        await first.set_model(ModelSelection(model="claude-opus-5", effort="high"))
        receipt = await first.send(HarnessInput("remember cobalt"))
        assert terminal_of(await collect_turn(first, receipt.turn_id, timeout=10)).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.data["model"] == "claude-opus-5"
        assert checkpoint.data["effort"] == "high"
        old_session = first.native_session_id
    finally:
        await first.stop()

    resumed = ClaudeAdapter().create({"claude_config_dir": str(tmp_path / "home")})
    await resumed.start(
        make_context(
            **context_values,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        options = fake_claude.options[-1]
        assert options.resume == old_session
        assert options.model == "claude-opus-5"
        assert options.effort == "high"
        receipt = await resumed.send(HarnessInput("recall"))
        terminal = terminal_of(await collect_turn(resumed, receipt.turn_id, timeout=10))
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.metadata["model"] == "claude-opus-5"
        assert terminal.result.metadata["effort"] == "high"
    finally:
        await resumed.stop()

    forked = ClaudeAdapter().create(
        {
            "claude_config_dir": str(tmp_path / "home"),
            "model": "claude-sonnet-5",
            "models": config["models"],
            "fork_session": True,
        }
    )
    await forked.start(
        make_context(
            **context_values,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        options = fake_claude.options[-1]
        assert options.model == "claude-sonnet-5"
        assert options.effort == "high"
        assert options.fork_session is True
        assert options.resume == old_session
    finally:
        await forked.stop()


async def test_session_store_option_and_delete(
    fake_claude: FakeClaudeState, tmp_path: Path
) -> None:
    class _Store:
        def __init__(self) -> None:
            self.sessions: dict[str, dict[str, object]] = {}

        async def append(self, key: object, entries: object) -> None:
            _ = key, entries

        async def load(self, key: object) -> None:
            _ = key
            return None

    store = _Store()
    config = {
        "claude_config_dir": str(tmp_path / "home"),
        "session_store": store,
        "session_store_flush": "eager",
    }
    harness = ClaudeAdapter().create(config)
    await harness.start(make_context(agent_id="store-agent", host_session_id="store-host"))
    try:
        options = fake_claude.options[-1]
        assert options.session_store is store
        assert options.session_store_flush == "eager"
        receipt = await harness.send(HarnessInput("hello with session store"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=10))
        assert terminal.phase is TurnPhase.FINISHED
        old_session = harness.native_session_id
        assert old_session and old_session in store.sessions
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        await harness.delete_session()
        assert old_session not in store.sessions
    finally:
        await harness.stop()

    stale = ClaudeAdapter().create(config)
    with pytest.raises(CheckpointError):
        await stale.start(
            make_context(
                agent_id="store-agent",
                host_session_id="store-host",
                checkpoint=checkpoint,
                resume_policy=ResumePolicy.REQUIRE,
            )
        )
    await stale.stop()
