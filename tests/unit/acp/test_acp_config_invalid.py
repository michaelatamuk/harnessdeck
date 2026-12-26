"""Invalid ACP adapter config cases."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck.core import ConfigurationError
from harnessdeck.harnesses.acp import AcpConfig


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"unknown": 1}, "unknown acp harness config keys"),
        ({"acp_bin": ""}, "acp_bin"),
        ({"acp_args": "abc"}, "acp_args"),
        ({"acp_args": [1]}, "acp_args"),
        ({"acp_command": "abc"}, "acp_command"),
        ({"acp_command": []}, "acp_command"),
        ({"acp_command": ["agent"], "acp_bin": "agent"}, "cannot be combined"),
        ({"acp_command": ["agent"], "acp_args": ["--x"]}, "cannot be combined"),
        ({"cwd": ""}, "cwd"),
        ({"cwd": 1}, "cwd"),
        ({"env": []}, "env"),
        ({"env": {"K": 1}}, "env"),
        ({"env": {"": "V"}}, "env"),
        ({"mcp_servers": "bad"}, "mcp_servers"),
        (
            {
                "mcp_servers": [
                    {"name": "x", "command": "python"},
                    {"name": "X", "command": "python"},
                ]
            },
            "duplicate MCP server name",
        ),
        ({"protocol_version": 2}, "protocol_version"),
        ({"protocol_version": 0}, "protocol_version"),
        ({"protocol_version": "1"}, "protocol_version"),
        ({"protocol_version": True}, "protocol_version"),
        ({"auth_method_id": ""}, "auth_method_id"),
        ({"additional_directories": "extra"}, "additional_directories"),
        ({"additional_directories": [""]}, "additional_directories"),
        ({"system_prompt_mode": "always"}, "system_prompt_mode"),
        ({"system_prompt_mode": ""}, "system_prompt_mode"),
        ({"request_timeout_s": 0}, "request_timeout_s"),
        ({"cancel_grace_s": 0}, "cancel_grace_s"),
        ({"close_timeout_s": -1}, "close_timeout_s"),
        ({"event_buffer_capacity": 0}, "event_buffer_capacity"),
        ({"event_buffer_capacity": True}, "event_buffer_capacity"),
    ],
)
def test_invalid_acp_config_is_rejected(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        AcpConfig.from_mapping(overrides)
