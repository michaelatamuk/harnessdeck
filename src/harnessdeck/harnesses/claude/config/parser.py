"""Validation orchestration for Claude Agent SDK adapter configuration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from .fields import collections, request_options
from .fields.agents_parser import parse_agents
from .fields.hooks_parser import hooks
from .fields.mcp_parser import mcp_servers
from .fields.scalars import (
    EFFORT_LEVELS,
    optional_text,
    parse_bool,
    parse_choice,
    parse_cli_path,
    parse_int,
    parse_optional_choice,
    parse_optional_int,
    parse_path,
    parse_positive_float,
    parse_session_id,
)

KNOWN_CONFIG_KEYS = frozenset(
    {
        "cwd",
        "cli_path",
        "settings",
        "setting_sources",
        "claude_config_dir",
        "env",
        "add_dirs",
        "system_prompt",
        "system_prompt_mode",
        "model",
        "fallback_model",
        "models",
        "effort",
        "thinking",
        "max_turns",
        "max_budget_usd",
        "task_budget",
        "include_partial_messages",
        "permission_mode",
        "allowed_tools",
        "disallowed_tools",
        "require_tool_approval",
        "mcp_servers",
        "skills",
        "agents",
        "hooks",
        "sandbox",
        "output_format",
        "fork_session",
        "continue_conversation",
        "session_id",
        "session_store",
        "session_store_flush",
        "event_buffer_capacity",
    }
)
_PERMISSION_MODES = frozenset({"default", "acceptEdits", "plan", "bypassPermissions", "dontAsk", "auto"})
_AGENT_KEYS = frozenset(
    {
        "description",
        "prompt",
        "tools",
        "disallowedTools",
        "model",
        "skills",
        "memory",
        "mcpServers",
        "initialPrompt",
        "maxTurns",
        "background",
        "effort",
        "permissionMode",
    }
)


class ClaudeConfigParser:
    """Parse raw config mappings into validated ClaudeConfig keyword values."""

    @classmethod
    def parse(cls, config: Mapping[str, Any] | None) -> dict[str, Any]:
        values = dict(config or {})
        unknown = sorted(set(values) - KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown claude harness config keys: {', '.join(unknown)}")
        model = optional_text(values.get("model"), "model")
        models = request_options.models(values.get("models"), model)
        if model is None and models:
            model = models[0].id
        continue_conversation = parse_bool(
            values.get("continue_conversation", False), "continue_conversation"
        )
        session_id = parse_session_id(values.get("session_id"))
        fork_session = parse_bool(values.get("fork_session", False), "fork_session")
        if continue_conversation and (session_id is not None or fork_session):
            raise ConfigurationError(
                "continue_conversation cannot be combined with session_id or fork_session"
            )
        return {
            "cwd": parse_path(values.get("cwd"), "cwd"),
            "cli_path": parse_cli_path(values.get("cli_path")),
            "settings": optional_text(values.get("settings"), "settings"),
            "setting_sources": collections.setting_sources(values.get("setting_sources", ())),
            "claude_config_dir": parse_path(values.get("claude_config_dir"), "claude_config_dir"),
            "env": collections.string_map(values.get("env"), "env"),
            "add_dirs": collections.paths(values.get("add_dirs", ()), "add_dirs"),
            "system_prompt": optional_text(values.get("system_prompt"), "system_prompt"),
            "system_prompt_mode": parse_choice(
                values.get("system_prompt_mode", "append"),
                "system_prompt_mode",
                {"append", "replace"},
            ),
            "model": model,
            "fallback_model": optional_text(values.get("fallback_model"), "fallback_model"),
            "models": models,
            "effort": parse_optional_choice(values.get("effort"), "effort", EFFORT_LEVELS),
            "thinking": request_options.thinking(values.get("thinking")),
            "max_turns": parse_optional_int(values.get("max_turns"), "max_turns", 1, 10_000),
            "max_budget_usd": parse_positive_float(
                values.get("max_budget_usd"), "max_budget_usd"
            ),
            "task_budget": request_options.task_budget(values.get("task_budget")),
            "include_partial_messages": parse_bool(
                values.get("include_partial_messages", True), "include_partial_messages"
            ),
            "permission_mode": parse_optional_choice(
                values.get("permission_mode", "default"), "permission_mode", _PERMISSION_MODES
            ),
            "allowed_tools": collections.string_sequence(
                values.get("allowed_tools", ()), "allowed_tools"
            ),
            "disallowed_tools": collections.string_sequence(
                values.get("disallowed_tools", ()), "disallowed_tools"
            ),
            "require_tool_approval": parse_bool(
                values.get("require_tool_approval", False), "require_tool_approval"
            ),
            "mcp_servers": mcp_servers(values.get("mcp_servers", ())),
            "skills": request_options.skills(values.get("skills")),
            "agents": parse_agents(
                values.get("agents"),
                allowed_keys=_AGENT_KEYS,
                permission_modes=_PERMISSION_MODES,
            ),
            "hooks": hooks(values.get("hooks")),
            "sandbox": collections.mapping(values.get("sandbox"), "sandbox"),
            "output_format": collections.mapping(values.get("output_format"), "output_format"),
            "fork_session": fork_session,
            "continue_conversation": continue_conversation,
            "session_id": session_id,
            "session_store": collections.session_store(values.get("session_store")),
            "session_store_flush": parse_choice(
                values.get("session_store_flush", "batched"),
                "session_store_flush",
                {"batched", "eager"},
            ),
            "event_buffer_capacity": parse_int(
                values.get("event_buffer_capacity", 1024), "event_buffer_capacity", 1, 10_000_000
            ),
        }


__all__ = ["KNOWN_CONFIG_KEYS", "ClaudeConfigParser"]
