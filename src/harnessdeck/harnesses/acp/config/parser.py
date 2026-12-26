"""Validation orchestration for ACP adapter configuration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ..support.constants import (
    DEFAULT_CANCEL_GRACE_S,
    DEFAULT_CLOSE_TIMEOUT_S,
    DEFAULT_REQUEST_TIMEOUT_S,
    PROTOCOL_VERSION,
)
from .fields import collections
from .fields.scalars import (
    optional_text,
    parse_int,
    parse_path,
    parse_positive_float,
    parse_protocol_version,
    parse_system_prompt_mode,
)

KNOWN_CONFIG_KEYS = frozenset(
    {
        "acp_bin",
        "acp_args",
        "acp_command",
        "cwd",
        "env",
        "mcp_servers",
        "protocol_version",
        "auth_method_id",
        "additional_directories",
        "system_prompt_mode",
        "request_timeout_s",
        "cancel_grace_s",
        "close_timeout_s",
        "event_buffer_capacity",
    }
)


class AcpConfigParser:
    """Parse raw config mappings into validated AcpConfig keyword values."""

    @classmethod
    def parse(cls, config: Mapping[str, Any] | None) -> dict[str, Any]:
        values = dict(config or {})
        unknown = sorted(set(values) - KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown acp harness config keys: {', '.join(unknown)}")
        acp_bin = optional_text(values.get("acp_bin"), "acp_bin")
        acp_args = collections.string_sequence(values.get("acp_args"), "acp_args")
        acp_command = collections.string_sequence(
            values.get("acp_command"), "acp_command", allow_empty=False
        )
        if acp_command and (acp_bin is not None or acp_args):
            raise ConfigurationError(
                "acp_command cannot be combined with acp_bin or acp_args"
            )
        return {
            "acp_bin": acp_bin,
            "acp_args": acp_args,
            "acp_command": acp_command,
            "cwd": parse_path(values.get("cwd"), "cwd"),
            "env": collections.string_map(values.get("env"), "env"),
            "mcp_servers": collections.mcp_servers(values.get("mcp_servers", ())),
            "protocol_version": parse_protocol_version(
                values.get("protocol_version", PROTOCOL_VERSION)
            ),
            "auth_method_id": optional_text(values.get("auth_method_id"), "auth_method_id"),
            "additional_directories": collections.path_sequence(
                values.get("additional_directories"), "additional_directories"
            ),
            "system_prompt_mode": parse_system_prompt_mode(values.get("system_prompt_mode")),
            "request_timeout_s": parse_positive_float(
                values.get("request_timeout_s", DEFAULT_REQUEST_TIMEOUT_S), "request_timeout_s"
            ),
            "cancel_grace_s": parse_positive_float(
                values.get("cancel_grace_s", DEFAULT_CANCEL_GRACE_S), "cancel_grace_s"
            ),
            "close_timeout_s": parse_positive_float(
                values.get("close_timeout_s", DEFAULT_CLOSE_TIMEOUT_S), "close_timeout_s"
            ),
            "event_buffer_capacity": parse_int(
                values.get("event_buffer_capacity", 1024),
                "event_buffer_capacity",
                1,
                10_000_000,
            ),
        }


__all__ = ["KNOWN_CONFIG_KEYS", "AcpConfigParser"]
