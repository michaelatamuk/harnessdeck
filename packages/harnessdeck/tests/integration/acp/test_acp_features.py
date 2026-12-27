"""Fake ACP agent tests for initialization, streaming, tools, and errors."""

from __future__ import annotations

import base64
import sys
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
from harnessdeck.core import UsageEvent
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.acp.helpers import (
    acp_config,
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


def _raws(events: list[Any]) -> list[RawEvent]:
    return [envelope.payload for envelope in events if isinstance(envelope.payload, RawEvent)]


async def test_initialize_session_capabilities_usage_and_metadata(
    acp_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context(workspace=str(workspace), instructions="Host instructions."))
    try:
        assert harness.native_session_id
        metadata = await harness.thread_metadata()
        assert metadata is not None
        assert metadata.native_id == harness.native_session_id
        assert metadata.source == "acp"
        assert metadata.title is None
        assert metadata.cwd == str(workspace.resolve())
        assert metadata.extra["protocol_version"] == 1
        assert metadata.extra["agent"]["name"] == "acp-fake-agent"
        assert metadata.extra["mode"] == "default"
        assert metadata.extra["config_options"][0]["currentValue"] == "fake-model"

        state = read_fake_state(acp_state_file)
        init = requests_for(state, "initialize")[-1]["params"]
        assert init == {
            "protocolVersion": 1,
            "clientCapabilities": {
                "fs": {"readTextFile": True, "writeTextFile": True}
            },
            "clientInfo": {"name": "harnessdeck", "title": "HarnessDeck", "version": "0.1.0"},
        }
        new_params = requests_for(state, "session/new")[-1]["params"]
        assert new_params["cwd"] == str(workspace.resolve())
        assert new_params["mcpServers"] == []
        assert new_params["systemPrompt"] == {
            "mode": "append",
            "content": [{"type": "text", "text": "Host instructions."}],
        }
        assert "additionalDirectories" not in new_params

        receipt, events = await _send(harness, "hello metadata")
        assert receipt.turn_id
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        result = terminal.result
        assert result is not None
        assert result.final_text == "Hello from fake!"
        assert result.usage.total_tokens == 42
        assert result.usage.cost_micros == 1000
        assert result.usage.currency == "USD"
        assert result.metadata["harness"] == "acp"
        assert result.metadata["session_id"] == harness.native_session_id
        assert result.metadata["protocol_version"] == 1
        assert result.metadata["agent"]["name"] == "acp-fake-agent"
        assert result.metadata["mode"] == "default"
        assert result.metadata["context_used"] == 42
        assert result.metadata["context_size"] == 1000
        assert result.metadata["stop_reason"] == "end_turn"
        assert isinstance(result.metadata["duration_ms"], int)
        deltas = [
            item.content
            for item in _outputs(events, OutputChannel.ANSWER, OutputOperation.DELTA)
        ]
        assert len(deltas) == 2
        assert "".join(deltas) == "Hello from fake!"
        finals = [item.content for item in _outputs(events, operation=OutputOperation.FINAL)]
        assert finals == ["Hello from fake!"]
        usage_events = [e.payload for e in events if isinstance(e.payload, UsageEvent)]
        assert usage_events and usage_events[-1].usage.total_tokens == 42
        assert usage_events[-1].usage.cost_micros == 1000
        assert harness.state is HarnessState.IDLE

        state = read_fake_state(acp_state_file)
        prompt_params = requests_for(state, "session/prompt")[-1]["params"]
        assert prompt_params == {
            "sessionId": harness.native_session_id,
            "prompt": [{"type": "text", "text": "hello metadata"}],
        }
        session = state["sessions"][str(harness.native_session_id)]
        assert session["turns"] == 1
        assert session["systemPrompt"]["mode"] == "append"
    finally:
        await harness.stop()


async def test_minimal_profile_prepends_instructions(acp_state_file: Path) -> None:
    harness = Runtime().registry.create(
        "acp", acp_config(acp_state_file, env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"})
    )
    await harness.start(make_context(instructions="Host instructions."))
    try:
        metadata = await harness.thread_metadata()
        assert metadata is not None
        assert "mode" not in metadata.extra
        assert "config_options" not in metadata.extra
        state = read_fake_state(acp_state_file)
        new_params = requests_for(state, "session/new")[-1]["params"]
        assert "systemPrompt" not in new_params
        _receipt, events = await _send(harness, "hello minimal")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        state = read_fake_state(acp_state_file)
        prompt_params = requests_for(state, "session/prompt")[-1]["params"]
        assert prompt_params["prompt"] == [
            {"type": "text", "text": "Host instructions."},
            {"type": "text", "text": "hello minimal"},
        ]
    finally:
        await harness.stop()


async def test_protocol_version_mismatch_is_rejected(acp_state_file: Path) -> None:
    harness = Runtime().registry.create(
        "acp",
        acp_config(acp_state_file, env={"HARNESSDECK_FAKE_ACP_PROTOCOL_VERSION": "2"}),
    )
    try:
        with pytest.raises(HarnessTurnError) as exc_info:
            await harness.start(make_context())
        assert exc_info.value.code == "acp_protocol_version_unsupported"
        assert "2" in exc_info.value.message
    finally:
        await harness.stop()


async def test_auth_required_and_configured_auth_method(acp_state_file: Path) -> None:
    auth_env = {"HARNESSDECK_FAKE_ACP_AUTH": "1"}
    missing = Runtime().registry.create(
        "acp", acp_config(acp_state_file, env=auth_env)
    )
    try:
        with pytest.raises(HarnessTurnError) as exc_info:
            await missing.start(make_context())
        assert exc_info.value.code == "acp_auth_required"
        assert "agent-login" in exc_info.value.message
        assert "terminal-login" in exc_info.value.message
    finally:
        await missing.stop()

    terminal = Runtime().registry.create(
        "acp", acp_config(acp_state_file, auth_method_id="terminal-login", env=auth_env)
    )
    try:
        with pytest.raises(ConfigurationError, match="terminal authentication"):
            await terminal.start(make_context())
    finally:
        await terminal.stop()

    unknown = Runtime().registry.create(
        "acp", acp_config(acp_state_file, auth_method_id="nope", env=auth_env)
    )
    try:
        with pytest.raises(ConfigurationError, match="unknown ACP auth method"):
            await unknown.start(make_context())
    finally:
        await unknown.stop()

    configured = Runtime().registry.create(
        "acp", acp_config(acp_state_file, auth_method_id="agent-login", env=auth_env)
    )
    await configured.start(make_context())
    try:
        _receipt, events = await _send(configured, "hello after auth")
        terminal_state = terminal_of(events)
        assert terminal_state.phase is TurnPhase.FINISHED
        assert terminal_state.result is not None
        assert terminal_state.result.final_text == "Hello from fake!"
        state = read_fake_state(acp_state_file)
        assert requests_for(state, "authenticate")[-1]["params"] == {
            "methodId": "agent-login"
        }
    finally:
        await configured.stop()


async def test_mcp_servers_are_mapped_with_secret_safety(
    acp_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config = acp_config(
        acp_state_file,
        cwd=str(workspace),
        mcp_servers=[
            {
                "name": "local",
                "transport": "stdio",
                "command": [sys.executable, "server.py"],
                "env": {"K": "V"},
                "timeout_s": 2.5,
            },
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"X-Test": "yes", "Authorization": "Bearer top-secret-token"},
            },
        ],
    )
    context_server = McpServerSpec.from_mapping(
        {"name": "ctx", "transport": "stdio", "command": [sys.executable, "ctx.py"]}
    )
    harness = Runtime().registry.create("acp", config)
    await harness.start(make_context(workspace=str(workspace), mcp_servers=[context_server]))
    try:
        state = read_fake_state(acp_state_file)
        params = requests_for(state, "session/new")[-1]["params"]
        servers = {item["name"]: item for item in params["mcpServers"]}
        assert set(servers) == {"local", "remote", "ctx"}
        assert Path(servers["local"]["command"]).resolve() == Path(sys.executable).resolve()
        assert servers["local"]["args"] == ["server.py"]
        assert servers["local"]["env"] == [{"name": "K", "value": "V"}]
        assert servers["remote"] == {
            "type": "http",
            "name": "remote",
            "url": "https://example.test/mcp",
            "headers": [
                {"name": "X-Test", "value": "yes"},
                {"name": "Authorization", "value": "Bearer top-secret-token"},
            ],
        }
        assert servers["ctx"]["args"] == ["ctx.py"]
        assert servers["ctx"]["env"] == []

        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert set(checkpoint.data) == {
            "protocol_version",
            "cwd",
            "agent_name",
            "agent_title",
            "agent_version",
        }
        rendered = repr(dict(checkpoint.data))
        assert "top-secret-token" not in rendered
        assert "Authorization" not in rendered
        assert "mcpServers" not in rendered
        assert "headers" not in rendered
        _receipt, events = await _send(harness, "hello mcp")
        assert terminal_of(events).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_mcp_capability_and_config_validation(
    acp_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    minimal_http = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"},
            mcp_servers=[
                {"name": "remote", "transport": "streamable-http", "url": "https://x.test"}
            ],
        ),
    )
    try:
        with pytest.raises(ConfigurationError, match=r"mcpCapabilities\.http"):
            await minimal_http.start(make_context(workspace=str(workspace)))
    finally:
        await minimal_http.stop()

    stdio_ok = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"},
            mcp_servers=[
                {"name": "local", "transport": "stdio", "command": [sys.executable, "s.py"]}
            ],
        ),
    )
    await stdio_ok.start(make_context(workspace=str(workspace)))
    await stdio_ok.stop()

    with_cwd = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            mcp_servers=[
                {
                    "name": "local",
                    "transport": "stdio",
                    "command": [sys.executable, "s.py"],
                    "cwd": str(workspace),
                }
            ],
        ),
    )
    try:
        with pytest.raises(ConfigurationError, match="cwd"):
            await with_cwd.start(make_context(workspace=str(workspace)))
    finally:
        await with_cwd.stop()

    duplicate = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            mcp_servers=[{"name": "Same", "command": [sys.executable, "s.py"]}],
        ),
    )
    context_server = McpServerSpec.from_mapping({"name": "same", "command": [sys.executable]})
    try:
        with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
            await duplicate.start(make_context(workspace=str(workspace), mcp_servers=[context_server]))
    finally:
        await duplicate.stop()

    missing_command_cfg = acp_config(acp_state_file)
    missing_command_cfg.pop("acp_command")
    missing_command = Runtime().registry.create("acp", missing_command_cfg)
    try:
        with pytest.raises(ConfigurationError, match="requires acp_bin or acp_command"):
            await missing_command.start(make_context(workspace=str(workspace)))
    finally:
        await missing_command.stop()


async def test_prompt_content_capabilities_and_validation(
    acp_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    image = workspace / "pixel.png"
    raw = b"\x89PNG\r\n\x1a\nfake"
    image.write_bytes(raw)

    full = Runtime().registry.create("acp", acp_config(acp_state_file, cwd=str(workspace)))
    await full.start(make_context(workspace=str(workspace), instructions=""))
    try:
        blocks_payload: Any = [
            {"type": "text", "text": "look"},
            {"type": "image", "path": "pixel.png"},
            {
                "type": "resource",
                "resource": {"uri": "file:///note.txt", "text": "note", "mimeType": "text/plain"},
            },
            {
                "type": "resource_link",
                "uri": "file:///doc.pdf",
                "name": "doc.pdf",
                "mimeType": "application/pdf",
            },
            {"type": "audio", "data": "aGk=", "mimeType": "audio/wav"},
        ]
        _receipt, events = await _send(full, blocks_payload)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        state = read_fake_state(acp_state_file)
        blocks = requests_for(state, "session/prompt")[-1]["params"]["prompt"]
        assert blocks[0] == {"type": "text", "text": "look"}
        assert blocks[1]["type"] == "image"
        assert blocks[1]["mimeType"] == "image/png"
        assert blocks[1]["data"] == base64.b64encode(raw).decode("ascii")
        assert blocks[2]["type"] == "resource"
        assert blocks[2]["resource"]["text"] == "note"
        assert blocks[3] == {
            "type": "resource_link",
            "uri": "file:///doc.pdf",
            "name": "doc.pdf",
            "mimeType": "application/pdf",
        }
        assert blocks[4] == {"type": "audio", "data": "aGk=", "mimeType": "audio/wav"}

        invalid = await full.send(HarnessInput({"type": "video"}))
        invalid_events = await collect_turn(full, invalid.turn_id, timeout=20)
        invalid_terminal = terminal_of(invalid_events)
        assert invalid_terminal.phase is TurnPhase.FAILED
        assert invalid_terminal.result is not None
        assert invalid_terminal.result.error is not None
        assert invalid_terminal.result.error.code == "acp_invalid_input"
    finally:
        await full.stop()

    minimal = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"},
        ),
    )
    await minimal.start(make_context(workspace=str(workspace), instructions=""))
    try:
        receipt = await minimal.send(HarnessInput({"images": [str(image)], "text": "x"}))
        events = await collect_turn(minimal, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == "acp_unsupported_content"
        recovery = await minimal.send(HarnessInput("hello recovery"))
        recovery_terminal = terminal_of(
            await collect_turn(minimal, recovery.turn_id, timeout=20)
        )
        assert recovery_terminal.phase is TurnPhase.FINISHED
    finally:
        await minimal.stop()


async def test_thought_tool_plan_raw_and_metadata_updates(acp_state_file: Path) -> None:
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context())
    try:
        _receipt, think_events = await _send(harness, "please think about this")
        reasoning = [
            item.content
            for item in _outputs(think_events, OutputChannel.REASONING, OutputOperation.DELTA)
        ]
        assert "".join(reasoning) == "thinking hard about the request"
        assert "".join(
            item.content
            for item in _outputs(think_events, OutputChannel.ANSWER, OutputOperation.DELTA)
        ) == "Hello from fake!"

        _receipt, tool_events = await _send(harness, "run tool add 12 and 30")
        tools = _tools(tool_events)
        assert [item.phase for item in tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.COMPLETED,
        ]
        assert tools[0].tool_call_id == tools[1].tool_call_id
        assert tools[0].name == "add"
        assert tools[0].arguments == {"a": 12, "b": 30}
        assert tools[1].result == 42
        assert any(raw.name == "acp.tool_call_update" for raw in _raws(tool_events))
        tool_terminal = terminal_of(tool_events)
        assert tool_terminal.result is not None
        assert tool_terminal.result.final_text == "The result is 42."
        assert "".join(
            item.content
            for item in _outputs(tool_events, OutputChannel.ANSWER, OutputOperation.DELTA)
        ) == "The result is 42."

        _receipt, fail_events = await _send(harness, "run tool fail now")
        failed_tools = _tools(fail_events)
        assert [item.phase for item in failed_tools] == [
            LifecyclePhase.STARTED,
            LifecyclePhase.FAILED,
        ]
        assert failed_tools[0].name == "explode"
        assert failed_tools[0].arguments == {"code": "broken"}
        assert failed_tools[1].error == "tool exploded"
        failed_terminal = terminal_of(fail_events)
        assert failed_terminal.result is not None
        assert failed_terminal.result.final_text == "The tool failed."

        _receipt, plan_events = await _send(harness, "plan event please")
        raw_by_name = {raw.name: raw for raw in _raws(plan_events)}
        assert "acp.plan" in raw_by_name
        assert "acp.available_commands_update" in raw_by_name
        assert raw_by_name["acp.plan"].data["entries"][0]["content"] == "Inspect the workspace"
        plan_terminal = terminal_of(plan_events)
        assert plan_terminal.result is not None
        assert plan_terminal.result.final_text == "Plan and raw events handled."

        _receipt, metadata_events = await _send(harness, "metadata info please")
        metadata_raws = {raw.name for raw in _raws(metadata_events)}
        assert {
            "acp.session_info_update",
            "acp.current_mode_update",
            "acp.config_option_update",
        } <= metadata_raws
        meta_terminal = terminal_of(metadata_events)
        assert meta_terminal.result is not None
        assert meta_terminal.result.metadata["mode"] == "plan"
        thread = await harness.thread_metadata()
        assert thread is not None
        assert thread.title == "Renamed ACP session"
        assert thread.extra["mode"] == "plan"
        assert thread.extra["config_options"][0]["currentValue"] == "fake-model-2"
    finally:
        await harness.stop()


@pytest.mark.parametrize(
    ("prompt", "expected_code", "retryable", "message_part", "expected_final"),
    [
        ("please-fail now", "acp_provider_unavailable", True, "fake provider failure", None),
        ("auth-401 now", "acp_auth_error", False, "Incorrect API key", None),
        ("rate-429 now", "acp_rate_limited", True, "Rate limit", None),
        ("max tokens now", "acp_max_tokens", False, "max_tokens", "partial answer"),
        ("refusal now", "acp_refusal", False, "refused", None),
    ],
)
async def test_prompt_failures_and_stop_reasons_recover(
    acp_state_file: Path,
    prompt: str,
    expected_code: str,
    retryable: bool,
    message_part: str,
    expected_final: str | None,
) -> None:
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context())
    try:
        _receipt, events = await _send(harness, prompt)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None
        assert terminal.result.error is not None
        assert terminal.result.error.code == expected_code
        assert terminal.result.error.retryable is retryable
        assert message_part in terminal.result.error.message
        assert terminal.result.final_text == expected_final
        assert harness.state is HarnessState.IDLE

        recovery = await harness.send(HarnessInput("hello after failure"))
        recovery_terminal = terminal_of(
            await collect_turn(harness, recovery.turn_id, timeout=20)
        )
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


async def test_additional_directories_and_system_prompt_modes(
    acp_state_file: Path, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    extra = tmp_path / "shared"
    workspace.mkdir()
    extra.mkdir()
    harness = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            additional_directories=[str(extra)],
            system_prompt_mode="override",
        ),
    )
    await harness.start(make_context(workspace=str(workspace), instructions="Override instructions."))
    try:
        state = read_fake_state(acp_state_file)
        params = requests_for(state, "session/new")[-1]["params"]
        assert params["additionalDirectories"] == [str(extra.resolve())]
        assert params["systemPrompt"] == {
            "mode": "override",
            "content": [{"type": "text", "text": "Override instructions."}],
        }
    finally:
        await harness.stop()

    minimal_prompt = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"},
            system_prompt_mode="append",
        ),
    )
    try:
        with pytest.raises(ConfigurationError, match="systemPrompt"):
            await minimal_prompt.start(make_context(instructions="Host instructions."))
    finally:
        await minimal_prompt.stop()

    minimal_dirs = Runtime().registry.create(
        "acp",
        acp_config(
            acp_state_file,
            cwd=str(workspace),
            env={"HARNESSDECK_FAKE_ACP_PROFILE": "minimal"},
            additional_directories=[str(extra)],
        ),
    )
    try:
        with pytest.raises(ConfigurationError, match="additionalDirectories"):
            await minimal_dirs.start(make_context(workspace=str(workspace)))
    finally:
        await minimal_dirs.stop()


async def test_portable_host_tools_are_rejected(acp_state_file: Path) -> None:
    tool = HostTool(
        name="add",
        description="Add numbers.",
        input_schema={"type": "object", "properties": {}},
        handler=lambda **kwargs: 1,
    )
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    try:
        with pytest.raises(ConfigurationError, match="HostTools"):
            await harness.start(make_context(tools=(tool,)))
    finally:
        await harness.stop()
