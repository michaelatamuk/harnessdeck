"""Unit tests for Claude adapter metadata and config validation without SDK import."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harnessdeck.core import Capability, HostCapability
from harnessdeck.harnesses.claude import ClaudeAdapter, ClaudeConfig


class _Store:
    async def append(self, key: Any, entries: Any) -> None:
        _ = key, entries

    async def load(self, key: Any) -> None:
        _ = key
        return None


def _hook(input_data: Any, tool_use_id: Any, context: Any) -> dict[str, Any]:
    _ = input_data, tool_use_id, context
    return {"continue": True}


def test_claude_metadata_does_not_import_sdk() -> None:
    adapter = ClaudeAdapter()
    assert adapter.info.name == "claude"
    assert adapter.info.capabilities == frozenset(
        {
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
            Capability.BUDGETS,
            Capability.HOOKS,
        }
    )
    assert adapter.info.optional_host_capabilities == frozenset({HostCapability.TOOL_APPROVAL})


def test_defaults_isolate_settings_sources() -> None:
    config = ClaudeConfig.from_mapping({})
    assert config.setting_sources == ()
    assert config.system_prompt_mode == "append"
    assert config.permission_mode == "default"
    assert config.include_partial_messages is True
    assert config.require_tool_approval is False
    assert config.models == ()


def test_rich_config_is_parsed(tmp_path: Path) -> None:
    hook = _hook
    store = _Store()
    values: dict[str, Any] = {
        "cwd": str(tmp_path / "workspace"),
        "cli_path": str(tmp_path / "claude.exe"),
        "settings": "{}",
        "setting_sources": ["project"],
        "claude_config_dir": str(tmp_path / "claude-home"),
        "env": {"ANTHROPIC_API_KEY": "sk-ant-test-secret-key"},
        "add_dirs": [str(tmp_path / "extra")],
        "system_prompt": "Be brief.",
        "system_prompt_mode": "replace",
        "model": "claude-sonnet-5",
        "fallback_model": "claude-opus-5",
        "models": [
            "claude-sonnet-5",
            {"id": "claude-opus-5", "display_name": "Opus", "efforts": ["low", "high"]},
        ],
        "effort": "high",
        "thinking": {"type": "enabled", "budget_tokens": 1024, "display": "summarized"},
        "max_turns": 4,
        "max_budget_usd": 1.5,
        "task_budget": {"total": 5000},
        "include_partial_messages": False,
        "permission_mode": "acceptEdits",
        "allowed_tools": ["Read", "Read"],
        "disallowed_tools": ["Bash"],
        "require_tool_approval": True,
        "mcp_servers": [
            {"name": "local", "transport": "stdio", "command": ["python", "server.py"], "env": {"K": "V"}},
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"Authorization": "Bearer secret"},
            },
        ],
        "skills": ["release", "review"],
        "agents": {
            "helper": {"description": "Helps", "prompt": "Help the user.", "tools": ["Read"]}
        },
        "hooks": {"PreToolUse": [hook]},
        "sandbox": {"enabled": True},
        "output_format": {"type": "json_schema", "schema": {"type": "object"}},
        "session_id": "12345678-1234-5678-1234-567812345678",
        "session_store": store,
        "session_store_flush": "eager",
        "event_buffer_capacity": 64,
    }
    config = ClaudeConfig.from_mapping(values)
    assert config.cwd == str((tmp_path / "workspace").resolve())
    assert config.cli_path == str(tmp_path / "claude.exe")
    assert config.setting_sources == ("project",)
    assert config.claude_config_dir == str((tmp_path / "claude-home").resolve())
    assert dict(config.env or {}) == {"ANTHROPIC_API_KEY": "sk-ant-test-secret-key"}
    assert config.add_dirs == (str((tmp_path / "extra").resolve()),)
    assert config.system_prompt_mode == "replace"
    assert config.model == "claude-sonnet-5"
    assert [option.id for option in config.models] == ["claude-sonnet-5", "claude-opus-5"]
    assert config.models[1].display_name == "Opus"
    assert config.models[1].efforts == ("low", "high")
    assert config.session_store is store
    assert config.session_store_flush == "eager"
    assert config.effort == "high"
    assert dict(config.thinking or {}) == {
        "type": "enabled",
        "budget_tokens": 1024,
        "display": "summarized",
    }
    assert config.max_turns == 4
    assert config.max_budget_usd == 1.5
    assert dict(config.task_budget or {}) == {"total": 5000}
    assert config.include_partial_messages is False
    assert config.permission_mode == "acceptEdits"
    assert config.allowed_tools == ("Read",)
    assert config.disallowed_tools == ("Bash",)
    assert config.require_tool_approval is True
    assert [server.name for server in config.mcp_servers] == ["local", "remote"]
    assert config.skills == ("release", "review")
    assert config.agents is not None and "helper" in config.agents
    assert config.hooks is not None and config.hooks["PreToolUse"] == (hook,)
    assert dict(config.sandbox or {}) == {"enabled": True}
    assert dict(config.output_format or {})["type"] == "json_schema"
    assert config.session_id == "12345678-1234-5678-1234-567812345678"
    assert config.event_buffer_capacity == 64


def test_skills_all_and_disabled_thinking_and_continue() -> None:
    config = ClaudeConfig.from_mapping(
        {
            "skills": "all",
            "thinking": {"type": "disabled"},
            "continue_conversation": True,
        }
    )
    assert config.skills == "all"
    assert dict(config.thinking or {}) == {"type": "disabled"}
    assert config.continue_conversation is True


def test_secrets_are_hidden_from_config_repr() -> None:
    config = ClaudeConfig.from_mapping(
        {
            "env": {"ANTHROPIC_API_KEY": "sk-ant-super-secret-key"},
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
    assert "sk-ant-super-secret-key" not in rendered
    assert "mcp-secret" not in rendered
