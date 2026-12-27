"""Unit tests for DeepSeek adapter metadata and config validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harnessdeck.core import Capability, HostCapability, McpServerSpec, McpTransport
from harnessdeck.harnesses.deepseek import DeepSeekAdapter, DeepSeekConfig, DeepSeekHarness


def test_deepseek_metadata_and_capabilities() -> None:
    adapter = DeepSeekAdapter()
    assert adapter.info.name == "deepseek"
    assert adapter.info.capabilities == frozenset(
        {
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.MCP_TOOLS,
        }
    )
    assert adapter.info.optional_host_capabilities == frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    )
    for unsupported in (
        Capability.STEER,
        Capability.GRACEFUL_ABORT,
        Capability.FORCE_ABORT,
        Capability.PAUSE_RESUME,
        Capability.HOST_TOOLS,
        Capability.MODEL_SELECTION,
        Capability.MODEL_DISCOVERY,
        Capability.DELETE_SESSION,
        Capability.STRUCTURED_OUTPUT,
        Capability.BUDGETS,
        Capability.HOOKS,
    ):
        assert not adapter.info.supports(unsupported)


def test_deepseek_config_defaults(tmp_path: Path) -> None:
    _ = tmp_path
    config = DeepSeekConfig.from_mapping({})
    assert config.dsh_home is None
    assert config.cwd is None
    assert config.runtime_cwd is None
    assert config.dsh_bin is None
    assert config.profile == "sdk"
    assert config.patches == ()
    assert config.env is None
    assert config.provider is None
    assert config.model is None
    assert config.reasoning_effort is None
    assert config.max_tokens is None
    assert config.base_url is None
    assert config.api_key is None
    assert config.approval_requests is True
    assert config.user_questions is True
    assert config.mcp_servers == ()
    assert config.initialize_timeout_s == 30.0
    assert config.request_timeout_s is None
    assert config.shutdown_timeout_s == 1.0
    assert config.event_buffer_capacity == 1024


def test_rich_deepseek_config_is_parsed(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"
    workspace = tmp_path / "workspace"
    runtime_cwd = tmp_path / "runtime"
    patch = tmp_path / "patch.yml"
    values: dict[str, Any] = {
        "dsh_home": str(home),
        "cwd": str(workspace),
        "runtime_cwd": str(runtime_cwd),
        "dsh_bin": "dsh-custom",
        "profile": "sdk-minimal",
        "patches": [str(patch)],
        "env": {"DEEPSEEK_API_KEY": "sk-test-secret-value"},
        "provider": "deepseek-official",
        "model": "deepseek-v4-pro",
        "reasoning_effort": "high",
        "max_tokens": 2048,
        "base_url": "https://api.example.test",
        "api_key": "sk-config-secret-value",
        "approval_requests": False,
        "user_questions": False,
        "mcp_servers": [
            {
                "name": "local",
                "transport": "stdio",
                "command": ["python", "server.py"],
                "env": {"K": "V"},
                "cwd": str(workspace),
                "timeout_s": 1.5,
            },
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"X-Test": "yes"},
            },
        ],
        "initialize_timeout_s": 12.5,
        "request_timeout_s": 42.0,
        "shutdown_timeout_s": 2.5,
        "event_buffer_capacity": 64,
    }
    config = DeepSeekConfig.from_mapping(values)
    assert config.dsh_home == str(home.resolve())
    assert config.cwd == str(workspace.resolve())
    assert config.runtime_cwd == str(runtime_cwd.resolve())
    assert config.dsh_bin == "dsh-custom"
    assert config.profile == "sdk-minimal"
    assert config.patches == (str(patch.resolve()),)
    assert config.env == {"DEEPSEEK_API_KEY": "sk-test-secret-value"}
    assert config.provider == "deepseek-official"
    assert config.model == "deepseek-v4-pro"
    assert config.reasoning_effort == "high"
    assert config.max_tokens == 2048
    assert config.base_url == "https://api.example.test"
    assert config.api_key == "sk-config-secret-value"
    assert config.approval_requests is False
    assert config.user_questions is False
    assert config.initialize_timeout_s == 12.5
    assert config.request_timeout_s == 42.0
    assert config.shutdown_timeout_s == 2.5
    assert config.event_buffer_capacity == 64
    assert [server.name for server in config.mcp_servers] == ["local", "remote"]
    local, remote = config.mcp_servers
    assert isinstance(local, McpServerSpec)
    assert local.transport is McpTransport.STDIO
    assert local.command == ("python", "server.py")
    assert local.env == {"K": "V"}
    assert local.cwd == str(workspace)
    assert local.timeout_s == 1.5
    assert remote.transport is McpTransport.STREAMABLE_HTTP
    assert remote.url == "https://example.test/mcp"
    assert remote.headers == {"X-Test": "yes"}
    rendered = repr(config)
    assert "sk-test-secret-value" not in rendered
    assert "sk-config-secret-value" not in rendered


def test_adapter_creates_unstarted_harness() -> None:
    harness = DeepSeekAdapter().create({"dsh_home": "~/explicit-dsh-home"})
    assert isinstance(harness, DeepSeekHarness)
    assert harness.info is DeepSeekAdapter.info
    assert harness.native_session_id is None
