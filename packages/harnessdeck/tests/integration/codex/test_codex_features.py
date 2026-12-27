"""Fake app-server tests for Codex streaming, failures, and model discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    ConfigurationError,
    HarnessInput,
    HarnessState,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    RawEvent,
    Runtime,
    TurnPhase,
)
from harnessdeck.core import UsageEvent
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.codex.helpers import (
    add_tool,
    codex_config,
    make_context,
    read_fake_state,
    requests_for,
)


async def _send(harness: Any, prompt: str) -> tuple[Any, list[Any]]:
    receipt = await harness.send(HarnessInput(prompt))
    events = await collect_turn(harness, receipt.turn_id, timeout=20)
    return receipt, events


async def test_thread_start_params_environment_and_tools(
    codex_fake_launcher: None, codex_state_file: Path, tmp_path: Path
) -> None:
    codex_home = tmp_path / "isolated-home"
    config = codex_config(
        codex_state_file,
        codex_home=str(codex_home),
        sandbox="workspace-write",
        approval_policy={
            "granular": {
                "mcp_elicitations": True,
                "rules": False,
                "sandbox_approval": True,
            }
        },
        base_instructions="Base codex prompt.",
        developer_instructions="Developer codex prompt.",
        config_overrides={"model_reasoning_summary": "concise"},
        mcp_servers=[
            {
                "name": "local",
                "transport": "stdio",
                "command": ["python", "server.py"],
                "env": {"K": "V"},
            },
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"X-Test": "yes"},
            },
        ],
    )
    harness = Runtime().registry.create(
        "codex", config
    )
    context = make_context(instructions="Host instructions.", tools=(add_tool(),))
    await harness.start(context)
    try:
        assert codex_home.is_dir()
        assert harness._connection.server_info["codexHome"] == str(codex_home.resolve())
        _receipt, events = await _send(harness, "hello params")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        state = read_fake_state(codex_state_file)
        starts = requests_for(state, "thread/start")
        assert len(starts) == 1
        params = starts[0]["params"]
        assert params["cwd"] == str(Path.cwd().resolve())
        assert params["sandbox"] == "workspace-write"
        assert params["approvalPolicy"]["granular"]["rules"] is False
        assert params["baseInstructions"] == "Base codex prompt."
        assert "Developer codex prompt." in params["developerInstructions"]
        assert "Host instructions." in params["developerInstructions"]
        assert params["config"]["model_reasoning_summary"] == "concise"
        mcp = params["config"]["mcp_servers"]
        assert mcp["local"]["command"] == "python"
        assert mcp["local"]["env"] == {"K": "V"}
        assert mcp["remote"]["url"] == "https://example.test/mcp"
        assert mcp["remote"]["http_headers"] == {"X-Test": "yes"}
        assert [tool["name"] for tool in params["dynamicTools"]] == ["add"]
        thread = next(iter(state["threads"].values()))
        assert thread["dynamicTools"][0]["inputSchema"]["properties"]["a"]["type"] == "number"
    finally:
        await harness.stop()


async def test_plain_turn_result_metadata_and_events(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "codex", codex_config(codex_state_file, model="codex-mini", effort="low")
    )
    await harness.start(make_context())
    try:
        receipt, events = await _send(harness, "hello metadata")
        assert receipt.turn_id
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        result = terminal.result
        assert result is not None
        assert result.final_text == "Hello from fake!"
        assert result.metadata["harness"] == "codex"
        assert result.metadata["model"] == "codex-mini"
        assert result.metadata["effort"] == "low"
        assert result.metadata["codex_version"] == "0.180.0"
        assert result.metadata["thread_id"] == harness.native_session_id
        assert result.metadata["turn_id"]
        assert result.duration_ms == 12
        deltas = [
            envelope.payload.content
            for envelope in events
            if isinstance(envelope.payload, OutputEvent)
            and envelope.payload.channel is OutputChannel.ANSWER
            and envelope.payload.operation is OutputOperation.DELTA
        ]
        assert "".join(deltas) == "Hello from fake!"
        finals = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, OutputEvent)
            and envelope.payload.operation is OutputOperation.FINAL
        ]
        assert [item.content for item in finals] == ["Hello from fake!"]
        usage_events = [e for e in events if isinstance(e.payload, UsageEvent)]
        assert usage_events and usage_events[-1].payload.usage.total_tokens == 8
        assert harness.state is HarnessState.IDLE
        state = read_fake_state(codex_state_file)
        start_params = requests_for(state, "turn/start")[-1]["params"]
        assert start_params["model"] == "codex-mini"
        assert start_params["effort"] == "low"
        assert "outputSchema" not in start_params
    finally:
        await harness.stop()


async def test_thread_metadata_reads_title_source_and_cwd(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "codex",
        codex_config(
            codex_state_file,
            thread_name="Release planning",
            thread_source="harnessdeck-test",
        ),
    )
    assert await harness.thread_metadata() is None
    await harness.start(make_context())
    try:
        metadata = await harness.thread_metadata()
        assert metadata is not None
        assert metadata.native_id == harness.native_session_id
        assert metadata.title == "Release planning"
        assert metadata.source == "appServer"
        assert metadata.thread_source == "harnessdeck-test"
        assert metadata.preview is None
        assert metadata.cwd == str(Path.cwd().resolve())
        assert metadata.model == "codex-mini"
        assert metadata.model_provider == "openai"
        assert metadata.forked_from is None
        state = read_fake_state(codex_state_file)
        assert requests_for(state, "thread/name/set")[-1]["params"] == {
            "threadId": harness.native_session_id,
            "name": "Release planning",
        }
        assert len(requests_for(state, "thread/read")) == 1
        assert await harness.thread_metadata() is not None
        state = read_fake_state(codex_state_file)
        assert len(requests_for(state, "thread/read")) == 2
    finally:
        await harness.stop()
    assert await harness.thread_metadata() is None


async def test_reasoning_deltas_use_reasoning_channel(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "please think about this")
        reasoning = [
            envelope.payload.content
            for envelope in events
            if isinstance(envelope.payload, OutputEvent)
            and envelope.payload.channel is OutputChannel.REASONING
        ]
        assert reasoning == ["thinking hard", "raw thought"]
        assert terminal_of(events).result is not None
        assert terminal_of(events).result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


async def test_unknown_plan_item_emits_raw_events(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "please show-plan")
        raws = [e.payload for e in events if isinstance(e.payload, RawEvent)]
        names = {raw.name for raw in raws}
        assert "item.plan.started" in names
        assert "item.plan.completed" in names
        assert terminal_of(events).result is not None
        assert terminal_of(events).result.final_text == "Plan complete."
    finally:
        await harness.stop()


async def test_structured_output_is_parsed_and_schema_sent(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "integer"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    harness = Runtime().registry.create(
        "codex", codex_config(codex_state_file, output_schema=schema)
    )
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "structured answer please")
        result = terminal_of(events).result
        assert result is not None
        assert result.structured_output == {"answer": 42}
        assert result.final_text == '{"answer": 42}'
        state = read_fake_state(codex_state_file)
        assert requests_for(state, "turn/start")[-1]["params"]["outputSchema"] == schema
    finally:
        await harness.stop()


async def test_large_unicode_jsonl_message(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "large-unicode payload")
        result = terminal_of(events).result
        assert result is not None
        assert result.final_text is not None
        assert result.final_text.startswith("λ\n")
        assert result.final_text.endswith("\n🚀 done")
        assert len(result.final_text) > 250_000
        deltas = [
            envelope.payload.content
            for envelope in events
            if isinstance(envelope.payload, OutputEvent)
            and envelope.payload.channel is OutputChannel.ANSWER
            and envelope.payload.operation is OutputOperation.DELTA
            and isinstance(envelope.payload.content, str)
        ]
        assert "".join(deltas) == result.final_text
    finally:
        await harness.stop()


@pytest.mark.parametrize(
    ("prompt", "expected_code", "retryable"),
    [
        ("auth-401 please", "codex_auth_error", False),
        ("rate-429 please", "codex_rate_limited", True),
        ("usage-limit please", "codex_usage_limit", False),
        ("please-fail now", "codex_provider_unavailable", True),
    ],
)
async def test_failures_are_classified_and_recover(
    codex_fake_launcher: None,
    codex_state_file: Path,
    prompt: str,
    expected_code: str,
    retryable: bool,
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, prompt)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code == expected_code
        assert terminal.result.error.retryable is retryable
        assert harness.state is HarnessState.IDLE
        _recovery, recovery_events = await _send(harness, "hello after failure")
        assert terminal_of(recovery_events).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_model_list_pagination_selection_and_errors(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    from harnessdeck import ModelSelection

    config = codex_config(codex_state_file, model="codex-mini")
    config["env"] = {
        **dict(config["env"]),
        "HARNESSDECK_FAKE_CODEX_MODEL_PAGE_SIZE": "1",
    }
    harness = Runtime().registry.create("codex", config)
    await harness.start(make_context())
    try:
        options = await harness.list_models()
        assert [option.id for option in options] == ["codex-mini", "codex-max"]
        assert options[0].display_name == "Codex Mini"
        assert options[0].efforts == ("low", "medium", "high")
        assert options[1].efforts == ("low", "high", "max")
        state = read_fake_state(codex_state_file)
        model_requests = requests_for(state, "model/list")
        assert len(model_requests) == 2
        assert "cursor" not in model_requests[0]["params"]
        assert model_requests[1]["params"]["cursor"] == "1"
        await harness.set_model(ModelSelection(model="codex-max", effort="high"))
        _receipt, events = await _send(harness, "selected model turn")
        result = terminal_of(events).result
        assert result is not None
        assert result.metadata["model"] == "codex-max"
        assert result.metadata["effort"] == "high"
        state = read_fake_state(codex_state_file)
        turn_params = requests_for(state, "turn/start")[-1]["params"]
        assert turn_params["model"] == "codex-max"
        assert turn_params["effort"] == "high"
        with pytest.raises(ConfigurationError, match="unknown codex model"):
            await harness.set_model(ModelSelection(model="does-not-exist"))
        with pytest.raises(ConfigurationError, match="unknown effort"):
            await harness.set_model(ModelSelection(effort="extreme"))
        with pytest.raises(ConfigurationError, match="unknown effort"):
            await harness.set_model(ModelSelection(model="codex-mini", effort="max"))
    finally:
        await harness.stop()


async def test_unconfigured_model_provider_raises_configuration_error(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "codex", codex_config(codex_state_file, model_provider="custom-provider")
    )
    await harness.start(make_context())
    try:
        with pytest.raises(ConfigurationError, match="model provider is not configured"):
            await harness.list_models()
    finally:
        await harness.stop()
