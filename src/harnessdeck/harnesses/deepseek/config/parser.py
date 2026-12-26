"""Validation orchestration for DeepSeek adapter configuration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from .fields import collections
from .fields.scalars import (
    optional_text,
    parse_bool,
    parse_int,
    parse_optional_int,
    parse_path,
    parse_positive_float,
    required_text,
)

KNOWN_CONFIG_KEYS = frozenset(
    {
        "dsh_home",
        "cwd",
        "runtime_cwd",
        "dsh_bin",
        "profile",
        "patches",
        "env",
        "provider",
        "model",
        "reasoning_effort",
        "max_tokens",
        "base_url",
        "api_key",
        "approval_requests",
        "user_questions",
        "mcp_servers",
        "initialize_timeout_s",
        "request_timeout_s",
        "shutdown_timeout_s",
        "event_buffer_capacity",
    }
)


class DeepSeekConfigParser:
    """Parse raw config mappings into validated DeepSeekConfig keyword values."""

    @classmethod
    def parse(cls, config: Mapping[str, Any] | None) -> dict[str, Any]:
        values = dict(config or {})
        unknown = sorted(set(values) - KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(
                f"unknown deepseek harness config keys: {', '.join(unknown)}"
            )
        return {
            "dsh_home": parse_path(values.get("dsh_home"), "dsh_home"),
            "cwd": parse_path(values.get("cwd"), "cwd"),
            "runtime_cwd": parse_path(values.get("runtime_cwd"), "runtime_cwd"),
            "dsh_bin": optional_text(values.get("dsh_bin"), "dsh_bin"),
            "profile": required_text(values.get("profile", "sdk"), "profile"),
            "patches": collections.path_sequence(values.get("patches", ()), "patches"),
            "env": collections.string_map(values.get("env"), "env"),
            "provider": optional_text(values.get("provider"), "provider"),
            "model": optional_text(values.get("model"), "model"),
            "reasoning_effort": optional_text(
                values.get("reasoning_effort"), "reasoning_effort"
            ),
            "max_tokens": parse_optional_int(
                values.get("max_tokens"), "max_tokens", 1, 10_000_000
            ),
            "base_url": optional_text(values.get("base_url"), "base_url"),
            "api_key": optional_text(values.get("api_key"), "api_key"),
            "approval_requests": parse_bool(
                values.get("approval_requests", True), "approval_requests"
            ),
            "user_questions": parse_bool(
                values.get("user_questions", True), "user_questions"
            ),
            "mcp_servers": collections.mcp_servers(values.get("mcp_servers", ())),
            "initialize_timeout_s": parse_positive_float(
                values.get("initialize_timeout_s", 30.0), "initialize_timeout_s"
            ),
            "request_timeout_s": parse_positive_float(
                values.get("request_timeout_s"), "request_timeout_s", allow_none=True
            ),
            "shutdown_timeout_s": parse_positive_float(
                values.get("shutdown_timeout_s", 1.0), "shutdown_timeout_s"
            ),
            "event_buffer_capacity": parse_int(
                values.get("event_buffer_capacity", 1024),
                "event_buffer_capacity",
                1,
                10_000_000,
            ),
        }


__all__ = ["KNOWN_CONFIG_KEYS", "DeepSeekConfigParser"]
