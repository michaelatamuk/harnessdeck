"""Fake runtime tests for DeepSeek streaming, tools, failures, and options."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    ConfigurationError,
    HarnessInput,
    HarnessState,
    HarnessTurnError,
    HostTool,
    LifecyclePhase,
    McpServerSpec,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    RawEvent,
    Runtime,
    ToolEvent,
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


async def _send(harness: Any, prompt: str) -> tuple[Any, list[Any]]:
    receipt = await harness.send(HarnessInput(prompt))
    events = await collect_turn(harness, receipt.turn_id, timeout=20)
    return receipt, events


def _outputs(
    events: list[Any],
    channel: OutputChannel | None = None,
    operation: OutputOperation | None = None,
) -> list[OutputEvent]:
    return [
        envelope.payload
        for envelope in events
        if isinstance(envelope.payload, OutputEvent)
        and (channel is None or envelope.payload.channel is channel)
        and (operation is None or envelope.payload.operation is operation)
    ]


def _tools(events: list[Any]) -> list[ToolEvent]:
    return [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]


async def test_initialize_params_launch_env_and_metadata(
    deepseek_fake_launcher: None, deepseek_state_file: Path, tmp_path: Path
) -> None:
    home = tmp_path / "explicit-dsh-home"
    env = {
        **fake_python_env(deepseek_state_file),
        "HARNESSDECK_FAKE_MARKER": "marker-value",
    }
    config = deepseek_config(
        deepseek_state_file,
        dsh_home=str(home),
        provider="deepseek-official",
        model="deepseek-v4-pro",
        reasoning_effort="high",
        max_tokens=2048,
        base_url="https://api.example.test",
        api_key="sk-integration-secret",
        env=env,
    )
    harness = Runtime().registry.create("deepseek", config)
    await harness.start(make_context(instructions="Host instructions."))
    try:
        assert home.is_dir()
        receipt, events = await _send(harness, "hello metadata")
        assert receipt.turn_id
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        result = terminal.result
        assert result is not None
        assert result.final_text == "Hello from fake!"
        assert result.finish_reason == "completed"
        assert result.usage.input_tokens == 5
        assert result.usage.output_tokens == 3
        assert result.usage.total_tokens == 8
        assert result.metadata["harness"] == "deepseek"
        assert result.metadata["provider"] == "deepseek-official"
        assert result.metadata["model"] == "deepseek-v4-pro"
        assert result.metadata["effort"] == "high"
        assert result.metadata["session_id"] == harness.native_session_id
        assert result.metadata["sdk_version"] == "0.3.0rc2"
        assert result.metadata["turn_number"] == 1
        assert result.metadata["finish_reason"] == "completed"
        deltas = [
            item.content
            for item in _outputs(events, OutputChannel.ANSWER, OutputOperation.DELTA)
        ]
        assert len(deltas) >= 2
        assert "".join(deltas) == "Hello from fake!"
        finals = [item.content for item in _outputs(events, operation=OutputOperation.FINAL)]
        assert finals == ["Hello from fake!"]
        assert harness.state is HarnessState.IDLE

        state = read_fake_state(deepseek_state_file)
        init = requests_for(state, "initialize")[-1]["params"]
        assert init == {
            "cwd": str(Path.cwd().resolve()),
            "provider": "deepseek-official",
            "model": "deepseek-v4-pro",
            "approvalRequests": True,
            "reasoningEffort": "high",
            "maxTokens": 2048,
            "capabilities": {"userQuestions": True},
        }
        query = requests_for(state, "session/query")[-1]["params"]
        assert query["sessionId"] == harness.native_session_id
        assert query["contentBlocks"] == [
            {"type": "text", "text": "Host instructions."},
            {"type": "text", "text": "hello metadata"},
        ]
        launch = launches(state)[-1]
        assert launch["profile"] == "sdk"
        assert launch["patches"] == []
        assert launch["dsh_home"] == str(home.resolve())
        assert launch["has_api_key"] is True
        assert launch["has_base_url"] is True
        assert launch["marker"] == "marker-value"
        session = state["sessions"][str(harness.native_session_id)]
        assert session["turns"] == 1
        assert session["prompts"] == ["Host instructions.\nhello metadata"]
        event_types = [event["type"] for event in session["events"]]
        assert "agent/inbox/spliced" in event_types
        assert "turn/start" in event_types
        assert "assistant/message" in event_types
        assert "turn/end" in event_types
    finally:
        await harness.stop()


async def test_default_route_omits_optional_initialize_fields(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "hello defaults")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.metadata["provider"] == "deepseek-official"
        assert terminal.result.metadata["model"] == "deepseek-v4-flash"
        assert "effort" not in terminal.result.metadata
        state = read_fake_state(deepseek_state_file)
        init = requests_for(state, "initialize")[-1]["params"]
        assert init == {
            "cwd": str(Path.cwd().resolve()),
            "provider": "deepseek-official",
            "model": "deepseek-v4-flash",
            "approvalRequests": True,
            "capabilities": {"userQuestions": True},
        }
        assert launches(state)[-1]["profile"] == "sdk"
    finally:
        await harness.stop()


async def test_reasoning_deltas_use_reasoning_channel(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "please think about this")
        reasoning = [item.content for item in _outputs(events, OutputChannel.REASONING)]
        assert len(reasoning) >= 2
        assert "".join(reasoning) == "thinking hard about the request"
        answer = [
            item.content
            for item in _outputs(events, OutputChannel.ANSWER, OutputOperation.DELTA)
        ]
        assert "".join(answer) == "Hello from fake!"
        terminal = terminal_of(events)
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.usage.total_tokens == 8
    finally:
        await harness.stop()


async def test_tool_events_map_success_and_failure(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "Please run the runtime tool add 12 and 30.")
        tools = _tools(events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.COMPLETED,
        ]
        assert tools[0].tool_call_id == tools[1].tool_call_id
        assert tools[0].name == "add"
        assert tools[0].arguments == {"a": 12, "b": 30}
        assert tools[1].result == 42
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The result is 42."
        deltas = "".join(
            item.content
            for item in _outputs(events, OutputChannel.ANSWER, OutputOperation.DELTA)
        )
        assert deltas == "The result is 42."

        _receipt, failed_events = await _send(harness, "Please run the runtime tool fail now.")
        failed_tools = _tools(failed_events)
        assert [item.phase for item in failed_tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        assert failed_tools[0].name == "explode"
        assert failed_tools[0].arguments == {"code": "broken"}
        assert failed_tools[1].error == "tool exploded"
        failed_terminal = terminal_of(failed_events)
        assert failed_terminal.phase is TurnPhase.FINISHED
        assert failed_terminal.result is not None
        assert failed_terminal.result.final_text == "The tool failed."
    finally:
        await harness.stop()


async def test_unknown_and_subagent_notifications_emit_raw_events(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, "emit an unknown event please")
        raws = [envelope.payload for envelope in events if isinstance(envelope.payload, RawEvent)]
        assert [raw.name for raw in raws] == ["deepseek.goal/updated"]
        assert raws[0].harness == "deepseek"
        assert raws[0].data["goal"]["status"] == "active"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Unknown event handled."

        _receipt, sub_events = await _send(harness, "please use a subagent")
        sub_raws = [
            envelope.payload
            for envelope in sub_events
            if isinstance(envelope.payload, RawEvent)
        ]
        assert [raw.name for raw in sub_raws] == [
            "subagent.started",
            "subagent.event",
            "subagent.finished",
        ]
        child_event = sub_raws[1].data
        assert child_event["session_id"].startswith("sub-")
        assert child_event["event_type"] == "assistant/message"
        assert child_event["data"]["message"]["content"][0]["text"] == "child reply"
        assert sub_raws[2].data["lastAssistantMessage"] == "child reply"
        sub_terminal = terminal_of(sub_events)
        assert sub_terminal.phase is TurnPhase.FINISHED
        assert sub_terminal.result is not None
        assert sub_terminal.result.final_text == "Subagent done."
    finally:
        await harness.stop()


@pytest.mark.parametrize(
    ("prompt", "expected_code", "expected_retryable", "message_part", "expected_final"),
    [
        ("please-fail now", "deepseek_provider_unavailable", True, "fake provider failure", None),
        ("auth-401 now", "deepseek_auth_error", False, "Incorrect API key", None),
        ("rate-429 now", "deepseek_rate_limited", True, "Rate limit", None),
        ("max tokens now", "deepseek_max_tokens", False, "max_tokens", "partial answer"),
    ],
)
async def test_failed_turns_are_classified_and_recover(
    deepseek_fake_launcher: None,
    deepseek_state_file: Path,
    prompt: str,
    expected_code: str,
    expected_retryable: bool,
    message_part: str,
    expected_final: str | None,
) -> None:
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, prompt)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == expected_code
        assert terminal.result.error.retryable is expected_retryable
        assert message_part in terminal.result.error.message
        assert terminal.result.final_text == expected_final
        assert harness.state is HarnessState.IDLE

        _recovery, recovery_events = await _send(harness, "recover with a plain turn")
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_mcp_servers_generate_temporary_patch_and_cleanup(
    deepseek_fake_launcher: None, deepseek_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config = deepseek_config(
        deepseek_state_file,
        cwd=str(workspace),
        mcp_servers=[
            {
                "name": "local",
                "transport": "stdio",
                "command": ["python", "server.py"],
                "env": {"K": "V"},
                "cwd": str(workspace),
                "timeout_s": 2.5,
            },
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"X-Test": "yes"},
            },
        ],
    )
    context_server = McpServerSpec.from_mapping(
        {"name": "ctx", "transport": "stdio", "command": ["python", "ctx.py"]}
    )
    harness = Runtime().registry.create("deepseek", config)
    await harness.start(make_context(workspace=str(workspace), mcp_servers=[context_server]))
    patch_path: Path | None = None
    try:
        _receipt, events = await _send(harness, "hello mcp")
        assert terminal_of(events).phase is TurnPhase.FINISHED
        state = read_fake_state(deepseek_state_file)
        launch = launches(state)[-1]
        assert launch["profile"] == "sdk"
        assert len(launch["patches"]) == 1
        patch_entry = launch["patches"][0]
        assert patch_entry["exists"] is True
        patch_path = Path(patch_entry["path"])
        assert patch_path.exists()
        patch = json.loads(patch_entry["content"])
        assert len(patch) == 1
        assert patch[0]["id"] == "mcp-manager"
        servers = patch[0]["config"]["servers"]
        assert sorted(servers) == ["ctx", "local", "remote"]
        assert servers["local"] == {
            "transport": "stdio",
            "command": "python",
            "args": ["server.py"],
            "env": {"K": "V"},
            "cwd": str(workspace),
            "startupTimeoutMs": 2500,
            "toolCallTimeoutMs": 2500,
        }
        assert servers["remote"] == {
            "transport": "streamable-http",
            "url": "https://example.test/mcp",
            "headers": {"X-Test": "yes"},
        }
        assert servers["ctx"] == {
            "transport": "stdio",
            "command": "python",
            "args": ["ctx.py"],
        }
        assert launch["cwd"] == str(workspace.resolve())
    finally:
        await harness.stop()
    assert patch_path is not None
    assert not patch_path.exists()


async def test_mcp_servers_reject_sdk_minimal_profile_and_duplicate_names(
    deepseek_fake_launcher: None, tmp_path: Path
) -> None:
    harness = Runtime().registry.create(
        "deepseek",
        {
            "dsh_home": str(tmp_path / "minimal-home"),
            "profile": "sdk-minimal",
            "mcp_servers": [{"name": "a", "command": ["python"]}],
        },
    )
    with pytest.raises(ConfigurationError, match="sdk-minimal"):
        await harness.start(make_context())
    await harness.stop()

    duplicate = Runtime().registry.create(
        "deepseek",
        {
            "dsh_home": str(tmp_path / "duplicate-home"),
            "mcp_servers": [{"name": "same", "command": ["python"]}],
        },
    )
    context_server = McpServerSpec.from_mapping({"name": "Same", "command": ["python"]})
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        await duplicate.start(make_context(mcp_servers=[context_server]))
    await duplicate.stop()


async def test_portable_host_tools_are_rejected(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    tool = HostTool(
        name="add",
        description="Add numbers.",
        input_schema={"type": "object", "properties": {}},
        handler=lambda **kwargs: 1,
    )
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file)
    )
    try:
        with pytest.raises(ConfigurationError, match="HostTools"):
            await harness.start(make_context(tools=(tool,)))
    finally:
        await harness.stop()


@pytest.mark.parametrize(
    ("overrides", "message_part"),
    [
        ({"model": "fake-unsupported-model"}, "unsupported model"),
        ({"provider": "fake-missing-provider"}, "provider not configured"),
        ({"reasoning_effort": "extreme"}, "unsupported reasoning effort"),
    ],
)
async def test_initialize_rejections_are_classified(
    deepseek_fake_launcher: None,
    deepseek_state_file: Path,
    overrides: dict[str, Any],
    message_part: str,
) -> None:
    harness = Runtime().registry.create(
        "deepseek", deepseek_config(deepseek_state_file, **overrides)
    )
    try:
        with pytest.raises(HarnessTurnError) as exc_info:
            await harness.start(make_context())
        assert message_part in exc_info.value.message
        assert exc_info.value.code == "deepseek_error"
    finally:
        await harness.stop()


async def test_missing_dsh_binary_is_reported_safely(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"
    missing = tmp_path / "missing-dsh-binary"
    harness = Runtime().registry.create(
        "deepseek",
        {
            "dsh_home": str(home),
            "dsh_bin": str(missing),
            "initialize_timeout_s": 1.0,
            "shutdown_timeout_s": 0.2,
        },
    )
    try:
        with pytest.raises(HarnessTurnError) as exc_info:
            await harness.start(make_context())
        assert exc_info.value.code == "deepseek_error"
        assert exc_info.value.message
    finally:
        await harness.stop()
