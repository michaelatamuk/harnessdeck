"""Unit tests for ACP adapter metadata and config validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harnessdeck.core import Capability, HostCapability, McpServerSpec, McpTransport
from harnessdeck.harnesses.acp import AcpAdapter, AcpConfig, AcpHarness


def test_acp_metadata_and_capabilities() -> None:
    adapter = AcpAdapter()
    assert adapter.info.name == "acp"
    assert adapter.info.capabilities == frozenset(
        {
            Capability.GRACEFUL_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.MCP_TOOLS,
        }
    )
    assert adapter.info.optional_host_capabilities == frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    )
    for unsupported in (
        Capability.STEER,
        Capability.FORCE_ABORT,
        Capability.PAUSE_RESUME,
        Capability.HOST_TOOLS,
        Capability.MODEL_SELECTION,
        Capability.MODEL_DISCOVERY,
        Capability.STRUCTURED_OUTPUT,
        Capability.BUDGETS,
        Capability.HOOKS,
    ):
        assert not adapter.info.supports(unsupported)


def test_acp_config_defaults() -> None:
    config = AcpConfig.from_mapping({})
    assert config.acp_bin is None
    assert config.acp_args == ()
    assert config.acp_command == ()
    assert config.cwd is None
    assert config.env is None
    assert config.mcp_servers == ()
    assert config.protocol_version == 1
    assert config.auth_method_id is None
    assert config.additional_directories == ()
    assert config.system_prompt_mode is None
    assert config.request_timeout_s == 30.0
    assert config.cancel_grace_s == 10.0
    assert config.close_timeout_s == 5.0
    assert config.event_buffer_capacity == 1024


def test_rich_acp_config_is_parsed(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    extra = tmp_path / "extra"
    values: dict[str, Any] = {
        "acp_bin": "example-agent",
        "acp_args": ["--acp", "--verbose"],
        "cwd": str(workspace),
        "env": {"API_TOKEN": "token-secret-value"},
        "mcp_servers": [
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
        "protocol_version": 1,
        "auth_method_id": "agent-login",
        "additional_directories": [str(extra)],
        "system_prompt_mode": "override",
        "request_timeout_s": 12.5,
        "cancel_grace_s": 3.5,
        "close_timeout_s": 2.5,
        "event_buffer_capacity": 64,
    }
    config = AcpConfig.from_mapping(values)
    assert config.acp_bin == "example-agent"
    assert config.acp_args == ("--acp", "--verbose")
    assert config.acp_command == ()
    assert config.cwd == str(workspace.resolve())
    assert config.env == {"API_TOKEN": "token-secret-value"}
    assert config.protocol_version == 1
    assert config.auth_method_id == "agent-login"
    assert config.additional_directories == (str(extra.resolve()),)
    assert config.system_prompt_mode == "override"
    assert config.request_timeout_s == 12.5
    assert config.cancel_grace_s == 3.5
    assert config.close_timeout_s == 2.5
    assert config.event_buffer_capacity == 64
    assert [server.name for server in config.mcp_servers] == ["local", "remote"]
    local, remote = config.mcp_servers
    assert isinstance(local, McpServerSpec)
    assert local.transport is McpTransport.STDIO
    assert local.env == {"K": "V"}
    assert remote.transport is McpTransport.STREAMABLE_HTTP
    assert remote.headers == {"X-Test": "yes"}
    assert "token-secret-value" not in repr(config)


def test_acp_command_config_is_parsed(tmp_path: Path) -> None:
    config = AcpConfig.from_mapping(
        {"acp_command": ["python", "-m", "agent"], "cwd": str(tmp_path)}
    )
    assert config.acp_command == ("python", "-m", "agent")
    assert config.acp_bin is None
    assert config.acp_args == ()


def test_adapter_creates_unstarted_harness() -> None:
    harness = AcpAdapter().create({"acp_command": ["python", "-m", "agent"]})
    assert isinstance(harness, AcpHarness)
    assert harness.info is AcpAdapter.info
    assert harness.native_session_id is None
