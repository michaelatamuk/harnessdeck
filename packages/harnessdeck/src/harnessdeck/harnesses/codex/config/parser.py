"""Validation orchestration for Codex adapter configuration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from .fields import structures
from .fields.scalars import (
    optional_callable,
    optional_text,
    parse_approval_policy,
    parse_bool,
    parse_int,
    parse_path,
    parse_positive_float,
    parse_sandbox,
    required_text,
)

KNOWN_CONFIG_KEYS = frozenset(
    {
        "codex_bin",
        "codex_home",
        "cwd",
        "env",
        "sandbox",
        "approval_policy",
        "model",
        "model_provider",
        "effort",
        "thread_name",
        "thread_source",
        "base_instructions",
        "developer_instructions",
        "config_overrides",
        "mcp_servers",
        "fork_session",
        "ephemeral",
        "require_tool_approval",
        "output_schema",
        "chatgpt_auth_provider",
        "request_timeout_s",
        "close_timeout_s",
        "event_buffer_capacity",
    }
)


class CodexConfigParser:
    """Parse raw config mappings into validated CodexConfig keyword values."""

    @classmethod
    def parse(cls, config: Mapping[str, Any] | None) -> dict[str, Any]:
        values = dict(config or {})
        unknown = sorted(set(values) - KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown codex harness config keys: {', '.join(unknown)}")
        return {
            "codex_bin": required_text(values.get("codex_bin", "codex"), "codex_bin"),
            "codex_home": parse_path(values.get("codex_home"), "codex_home"),
            "cwd": parse_path(values.get("cwd"), "cwd"),
            "env": structures.string_map(values.get("env"), "env"),
            "sandbox": parse_sandbox(values.get("sandbox", "read-only")),
            "approval_policy": parse_approval_policy(
                values.get("approval_policy", "on-request")
            ),
            "model": optional_text(values.get("model"), "model"),
            "model_provider": optional_text(values.get("model_provider"), "model_provider"),
            "effort": optional_text(values.get("effort"), "effort"),
            "thread_name": optional_text(values.get("thread_name"), "thread_name"),
            "thread_source": optional_text(values.get("thread_source"), "thread_source"),
            "base_instructions": optional_text(
                values.get("base_instructions"), "base_instructions"
            ),
            "developer_instructions": optional_text(
                values.get("developer_instructions"), "developer_instructions"
            ),
            "config_overrides": structures.mapping(
                values.get("config_overrides"), "config_overrides"
            ),
            "mcp_servers": structures.mcp_servers(values.get("mcp_servers", ())),
            "fork_session": parse_bool(values.get("fork_session", False), "fork_session"),
            "ephemeral": parse_bool(values.get("ephemeral", False), "ephemeral"),
            "require_tool_approval": parse_bool(
                values.get("require_tool_approval", False), "require_tool_approval"
            ),
            "output_schema": structures.mapping(values.get("output_schema"), "output_schema"),
            "chatgpt_auth_provider": optional_callable(
                values.get("chatgpt_auth_provider"), "chatgpt_auth_provider"
            ),
            "request_timeout_s": parse_positive_float(
                values.get("request_timeout_s", 30.0), "request_timeout_s"
            ),
            "close_timeout_s": parse_positive_float(
                values.get("close_timeout_s", 5.0), "close_timeout_s"
            ),
            "event_buffer_capacity": parse_int(
                values.get("event_buffer_capacity", 1024),
                "event_buffer_capacity",
                1,
                10_000_000,
            ),
        }


__all__ = ["KNOWN_CONFIG_KEYS", "CodexConfigParser"]
