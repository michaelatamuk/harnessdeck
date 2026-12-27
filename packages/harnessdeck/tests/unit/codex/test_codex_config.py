"""Unit tests for Codex adapter metadata and config validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harnessdeck.core import Capability, HostCapability
from harnessdeck.harnesses.codex import CodexAdapter, CodexConfig


def test_codex_metadata_and_capabilities() -> None:
    adapter = CodexAdapter()
    assert adapter.info.name == "codex"
    assert adapter.info.capabilities == frozenset(
        {
            Capability.STEER,
            Capability.GRACEFUL_ABORT,
            Capability.FORCE_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.HOST_TOOLS,
            Capability.MCP_TOOLS,
            Capability.MODEL_SELECTION,
            Capability.MODEL_DISCOVERY,
            Capability.STRUCTURED_OUTPUT,
        }
    )
    assert adapter.info.optional_host_capabilities == frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    )
    assert Capability.PAUSE_RESUME not in adapter.info.capabilities
    assert Capability.BUDGETS not in adapter.info.capabilities
    assert Capability.HOOKS not in adapter.info.capabilities


def test_codex_config_defaults() -> None:
    config = CodexConfig.from_mapping({})
    assert config.codex_bin == "codex"
    assert config.codex_home is None
    assert config.cwd is None
    assert config.env is None
    assert config.sandbox == "read-only"
    assert config.approval_policy == "on-request"
    assert config.model is None
    assert config.model_provider is None
    assert config.effort is None
    assert config.thread_name is None
    assert config.thread_source is None
    assert config.base_instructions is None
    assert config.developer_instructions is None
    assert config.config_overrides is None
    assert config.mcp_servers == ()
    assert config.fork_session is False
    assert config.ephemeral is False
    assert config.require_tool_approval is False
    assert config.output_schema is None
    assert config.chatgpt_auth_provider is None
    assert config.request_timeout_s == 30.0
    assert config.close_timeout_s == 5.0
    assert config.event_buffer_capacity == 1024


def test_rich_codex_config_is_parsed(tmp_path: Path) -> None:
    def auth_provider(**kwargs: Any) -> dict[str, str]:
        _ = kwargs
        return {}

    values: dict[str, Any] = {
        "codex_bin": "codex-custom",
        "codex_home": str(tmp_path / "codex-home"),
        "cwd": str(tmp_path / "workspace"),
        "env": {"OPENAI_API_KEY": "sk-test-secret-value"},
        "sandbox": "full-access",
        "approval_policy": {
            "granular": {
                "mcp_elicitations": True,
                "rules": False,
                "sandbox_approval": True,
                "request_permissions": False,
            }
        },
        "model": "codex-max",
        "model_provider": "openai",
        "effort": "high",
        "thread_name": "Release planning",
        "thread_source": "harnessdeck-test",
        "base_instructions": "Base prompt.",
        "developer_instructions": "Developer prompt.",
        "config_overrides": {"model_reasoning_summary": "concise"},
        "mcp_servers": [
            {
                "name": "local",
                "transport": "stdio",
                "command": ["python", "server.py"],
                "env": {"K": "V"},
                "cwd": str(tmp_path / "mcp-cwd"),
                "timeout_s": 12.5,
            },
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"Authorization": "Bearer secret"},
                "timeout_s": 4,
            },
        ],
        "fork_session": True,
        "ephemeral": True,
        "require_tool_approval": True,
        "output_schema": {
            "type": "object",
            "properties": {"answer": {"type": "integer"}},
            "required": ["answer"],
        },
        "chatgpt_auth_provider": auth_provider,
        "request_timeout_s": 12,
        "close_timeout_s": 2.5,
        "event_buffer_capacity": 64,
    }
    config = CodexConfig.from_mapping(values)
    assert config.codex_bin == "codex-custom"
    assert config.codex_home == str((tmp_path / "codex-home").resolve())
    assert config.cwd == str((tmp_path / "workspace").resolve())
    assert dict(config.env or {}) == {"OPENAI_API_KEY": "sk-test-secret-value"}
    assert config.sandbox == "danger-full-access"
    assert dict(config.approval_policy) == {
        "granular": {
            "mcp_elicitations": True,
            "rules": False,
            "sandbox_approval": True,
            "request_permissions": False,
        }
    }
    assert config.model == "codex-max"
    assert config.model_provider == "openai"
    assert config.effort == "high"
    assert config.thread_name == "Release planning"
    assert config.thread_source == "harnessdeck-test"
    assert config.base_instructions == "Base prompt."
    assert config.developer_instructions == "Developer prompt."
    assert dict(config.config_overrides or {}) == {"model_reasoning_summary": "concise"}
    assert [server.name for server in config.mcp_servers] == ["local", "remote"]
    assert config.mcp_servers[0].cwd == str(tmp_path / "mcp-cwd")
    assert config.mcp_servers[0].timeout_s == 12.5
    assert config.mcp_servers[1].headers == {"Authorization": "Bearer secret"}
    assert config.fork_session is True
    assert config.ephemeral is True
    assert config.require_tool_approval is True
    assert dict(config.output_schema or {})["type"] == "object"
    assert config.chatgpt_auth_provider is auth_provider
    assert "auth_provider" not in repr(config)
    assert config.request_timeout_s == 12.0
    assert config.close_timeout_s == 2.5
    assert config.event_buffer_capacity == 64


def test_string_booleans_and_sandbox_modes() -> None:
    config = CodexConfig.from_mapping(
        {
            "sandbox": "workspace-write",
            "approval_policy": "never",
            "fork_session": "true",
            "ephemeral": "1",
            "require_tool_approval": "yes",
        }
    )
    assert config.sandbox == "workspace-write"
    assert config.approval_policy == "never"
    assert config.fork_session is True
    assert config.ephemeral is True
    assert config.require_tool_approval is True


def test_secrets_are_hidden_from_config_repr() -> None:
    config = CodexConfig.from_mapping(
        {
            "env": {"OPENAI_API_KEY": "sk-super-secret-key"},
            "mcp_servers": [
                {
                    "name": "remote",
                    "transport": "streamable-http",
                    "url": "https://example.test/mcp",
                    "headers": {"Authorization": "Bearer mcp-secret"},
                }
            ],
        }
    )
    rendered = f"{config!r} {config!s}"
    assert "sk-super-secret-key" not in rendered
    assert "mcp-secret" not in rendered
