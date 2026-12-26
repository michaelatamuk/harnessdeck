"""Invalid Claude adapter config cases."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck.core import ConfigurationError
from harnessdeck.harnesses.claude import ClaudeConfig


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"unknown": 1}, "unknown claude harness config keys"),
        ({"cwd": ""}, "cwd"),
        ({"env": {"K": 1}}, "env"),
        ({"setting_sources": "project"}, "setting_sources"),
        ({"setting_sources": ["bogus"]}, "setting_sources"),
        ({"system_prompt_mode": "other"}, "system_prompt_mode"),
        ({"effort": "huge"}, "effort"),
        ({"max_turns": 0}, "max_turns"),
        ({"max_budget_usd": 0}, "max_budget_usd"),
        ({"max_budget_usd": True}, "max_budget_usd"),
        ({"task_budget": {"total": 0}}, "task_budget.total"),
        ({"task_budget": {"bogus": 1}}, "task_budget"),
        ({"thinking": "enabled"}, "thinking"),
        ({"thinking": {"type": "enabled"}}, "budget_tokens"),
        ({"thinking": {"type": "adaptive", "budget_tokens": 5}}, "budget_tokens"),
        ({"thinking": {"type": "disabled", "display": "weird"}}, "display"),
        ({"permission_mode": "other"}, "permission_mode"),
        ({"allowed_tools": "Read"}, "allowed_tools"),
        ({"require_tool_approval": "maybe"}, "require_tool_approval"),
        ({"models": []}, "models"),
        ({"models": [{"id": "a", "bogus": 1}]}, "unknown model option"),
        ({"models": [{"id": "a", "efforts": "high"}]}, "efforts"),
        ({"models": [{"id": "a", "efforts": [""]}]}, "efforts"),
        ({"session_store": object()}, "session_store"),
        ({"session_store_flush": "later"}, "session_store_flush"),
        ({"models": ["a", "a"]}, "duplicate"),
        ({"model": "a", "models": ["b"]}, "include"),
        ({"mcp_servers": "bad"}, "mcp_servers"),
        (
            {"mcp_servers": [{"name": "x", "command": "python", "cwd": "/tmp"}]},
            "does not support cwd",
        ),
        (
            {"mcp_servers": [{"name": "x", "command": "python", "timeout_s": 5}]},
            "does not support timeout_s",
        ),
        (
            {"mcp_servers": [{"name": "x", "command": "python"}, {"name": "X", "command": "python"}]},
            "duplicate MCP server name",
        ),
        ({"skills": "some"}, "skills"),
        ({"skills": [""]}, "skills"),
        ({"agents": {}}, "agents"),
        ({"agents": {"a": {"description": "x"}}}, "prompt"),
        ({"agents": {"a": {"description": "x", "prompt": "p", "bogus": 1}}}, "unknown keys"),
        ({"agents": {"a": {"description": "x", "prompt": "p", "memory": "bad"}}}, "memory"),
        ({"hooks": {"BadEvent": [print]}}, "hooks event"),
        ({"hooks": {"PreToolUse": []}}, "PreToolUse"),
        ({"hooks": {"PreToolUse": [1]}}, "async callables"),
        ({"sandbox": "on"}, "sandbox"),
        ({"output_format": "json"}, "output_format"),
        ({"session_id": "not-a-uuid"}, "session_id"),
        (
            {"session_id": "12345678-1234-5678-1234-567812345678", "continue_conversation": True},
            "continue_conversation",
        ),
        ({"fork_session": True, "continue_conversation": True}, "continue_conversation"),
        ({"event_buffer_capacity": 0}, "event_buffer_capacity"),
    ],
)
def test_invalid_config_is_rejected(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        ClaudeConfig.from_mapping(overrides)
