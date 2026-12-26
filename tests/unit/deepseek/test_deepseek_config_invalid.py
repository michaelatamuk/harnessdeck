"""Invalid DeepSeek adapter config cases."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck.core import ConfigurationError
from harnessdeck.harnesses.deepseek import DeepSeekConfig


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"unknown": 1}, "unknown deepseek harness config keys"),
        ({"dsh_home": ""}, "dsh_home"),
        ({"dsh_home": 123}, "dsh_home"),
        ({"cwd": " "}, "cwd"),
        ({"runtime_cwd": 5}, "runtime_cwd"),
        ({"dsh_bin": ""}, "dsh_bin"),
        ({"profile": ""}, "profile"),
        ({"patches": "patch.yml"}, "patches"),
        ({"patches": [""]}, "patches"),
        ({"env": []}, "env"),
        ({"env": {"K": 1}}, "env"),
        ({"env": {"": "V"}}, "env"),
        ({"provider": ""}, "provider"),
        ({"model": " "}, "model"),
        ({"reasoning_effort": ""}, "reasoning_effort"),
        ({"max_tokens": 0}, "max_tokens"),
        ({"max_tokens": 10_000_001}, "max_tokens"),
        ({"max_tokens": True}, "max_tokens"),
        ({"max_tokens": 1.5}, "max_tokens"),
        ({"base_url": ""}, "base_url"),
        ({"api_key": 1}, "api_key"),
        ({"approval_requests": "yes"}, "approval_requests"),
        ({"user_questions": 1}, "user_questions"),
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
        ({"initialize_timeout_s": 0}, "initialize_timeout_s"),
        ({"request_timeout_s": 0}, "request_timeout_s"),
        ({"shutdown_timeout_s": -1}, "shutdown_timeout_s"),
        ({"event_buffer_capacity": 0}, "event_buffer_capacity"),
        ({"event_buffer_capacity": True}, "event_buffer_capacity"),
    ],
)
def test_invalid_deepseek_config_is_rejected(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(ConfigurationError, match=message):
        DeepSeekConfig.from_mapping(overrides)
