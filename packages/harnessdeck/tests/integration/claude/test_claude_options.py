from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    ConfigurationError,
    McpServerSpec,
)
from harnessdeck.harnesses.claude import ClaudeAdapter
from tests.integration.claude.helpers import add_tool, make_context
from tests.integration.fixtures.claude_fake import FakeClaudeState


async def test_options_forwarded_and_settings_isolated(
    fake_claude: FakeClaudeState, tmp_path: Path
) -> None:
    hook_calls: list[Any] = []

    def hook(input_data: Any, tool_use_id: Any, context: Any) -> dict[str, Any]:
        hook_calls.append((input_data, tool_use_id, context))
        return {"continue": True}

    config: dict[str, Any] = {
        "cwd": str(tmp_path / "work"),
        "claude_config_dir": str(tmp_path / "claude-home"),
        "env": {"ANTHROPIC_API_KEY": "sk-ant-test-secret"},
        "add_dirs": [str(tmp_path / "extra")],
        "system_prompt": "Fallback prompt.",
        "model": "claude-sonnet-5",
        "fallback_model": "claude-opus-5",
        "effort": "high",
        "thinking": {"type": "enabled", "budget_tokens": 1024},
        "max_turns": 4,
        "max_budget_usd": 2.5,
        "task_budget": {"total": 5000},
        "include_partial_messages": False,
        "permission_mode": "acceptEdits",
        "allowed_tools": ["Read"],
        "disallowed_tools": ["Bash"],
        "skills": ["review"],
        "agents": {"helper": {"description": "Helps", "prompt": "Help the user."}},
        "hooks": {"PreToolUse": [hook]},
        "sandbox": {"enabled": True},
        "output_format": {"type": "json_schema", "schema": {"type": "object"}},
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
                "headers": {"Authorization": "Bearer secret"},
            },
        ],
    }
    harness = ClaudeAdapter().create(config)
    await harness.start(make_context(instructions="Host instructions."))
    try:
        options = fake_claude.options[-1]
        assert options.cwd == str((tmp_path / "work").resolve())
        assert options.setting_sources == []
        assert options.env["ANTHROPIC_API_KEY"] == "sk-ant-test-secret"
        assert options.env["CLAUDE_CONFIG_DIR"] == str((tmp_path / "claude-home").resolve())
        assert (tmp_path / "claude-home").is_dir()
        assert options.add_dirs == [str((tmp_path / "extra").resolve())]
        assert options.system_prompt == {
            "type": "preset",
            "preset": "claude_code",
            "append": "Host instructions.",
        }
        assert options.model == "claude-sonnet-5"
        assert options.fallback_model == "claude-opus-5"
        assert options.effort == "high"
        assert options.thinking == {"type": "enabled", "budget_tokens": 1024}
        assert options.max_turns == 4
        assert options.max_budget_usd == 2.5
        assert options.task_budget == {"total": 5000}
        assert options.include_partial_messages is False
        assert options.permission_mode == "acceptEdits"
        assert options.allowed_tools == ["Read"]
        assert options.disallowed_tools == ["Bash"]
        assert options.skills == ["review"]
        assert options.agents is not None and options.agents["helper"].description == "Helps"
        assert options.hooks is not None and len(options.hooks["PreToolUse"]) == 1
        assert options.sandbox == {"enabled": True}
        assert options.output_format == {
            "type": "json_schema",
            "schema": {"type": "object"},
        }
        assert options.mcp_servers["local"] == {
            "type": "stdio",
            "command": "python",
            "args": ["server.py"],
            "env": {"K": "V"},
        }
        assert options.mcp_servers["remote"] == {
            "type": "http",
            "url": "https://example.test/mcp",
            "headers": {"Authorization": "Bearer secret"},
        }
        # Per-server tool timeout maps to the CLI toolTimeoutMs field.
        timeout_harness = ClaudeAdapter().create(
            {
                "mcp_servers": [
                    {
                        "name": "slow",
                        "transport": "stdio",
                        "command": ["python", "server.py"],
                        "timeout_s": 5,
                    }
                ]
            }
        )
        await timeout_harness.start(make_context())
        try:
            assert fake_claude.options[-1].mcp_servers["slow"]["toolTimeoutMs"] == 5000
        finally:
            await timeout_harness.stop()
        assert hook_calls == []
    finally:
        await harness.stop()


async def test_context_env_is_merged_with_config_env(fake_claude: FakeClaudeState) -> None:
    harness = ClaudeAdapter().create(
        {"env": {"FROM_CONFIG": "1", "SHARED": "config"}, "claude_config_dir": None}
    )
    await harness.start(
        make_context(env={"FROM_CONTEXT": "1", "SHARED": "context"})
    )
    try:
        options = fake_claude.options[-1]
        assert options.env["FROM_CONFIG"] == "1"
        assert options.env["FROM_CONTEXT"] == "1"
        assert options.env["SHARED"] == "context"
    finally:
        await harness.stop()


async def test_system_prompt_replace_mode(fake_claude: FakeClaudeState) -> None:
    harness = ClaudeAdapter().create(
        {"system_prompt": "Fallback.", "system_prompt_mode": "replace"}
    )
    await harness.start(make_context(instructions="Replace system prompt."))
    try:
        assert fake_claude.options[-1].system_prompt == {
            "type": "custom",
            "prompt": "Replace system prompt.",
        }
    finally:
        await harness.stop()

    no_instructions = ClaudeAdapter().create(
        {"system_prompt": "Fallback.", "system_prompt_mode": "replace"}
    )
    await no_instructions.start(make_context(instructions=""))
    try:
        assert fake_claude.options[-1].system_prompt == {
            "type": "custom",
            "prompt": "Fallback.",
        }
    finally:
        await no_instructions.stop()


async def test_context_mcp_validation_and_reserved_tool_server(
    fake_claude: FakeClaudeState,
) -> None:

    harness = ClaudeAdapter().create({})
    with pytest.raises(ConfigurationError, match="does not support cwd"):
        await harness.start(
            make_context(
                mcp_servers=[
                    McpServerSpec.from_mapping(
                        {"name": "local", "command": "python", "cwd": "/tmp"}
                    )
                ]
            )
        )
    await harness.stop()

    harness = ClaudeAdapter().create({})
    with pytest.raises(ConfigurationError, match="reserved for portable HostTools"):
        await harness.start(
            make_context(
                tools=(add_tool(),),
                mcp_servers=[
                    McpServerSpec.from_mapping({"name": "harnessdeck", "command": "python"})
                ],
            )
        )
    await harness.stop()
    _ = fake_claude
