"""Invalid Codex adapter config cases."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck.core import ConfigurationError
from harnessdeck.harnesses.codex import CodexConfig


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"unknown": 1}, "unknown codex harness config keys"),
        ({"codex_bin": ""}, "codex_bin"),
        ({"cwd": ""}, "cwd"),
        ({"codex_home": "  "}, "codex_home"),
        ({"env": {"K": 1}}, "env"),
        ({"env": []}, "env"),
        ({"sandbox": "on"}, "sandbox"),
        ({"approval_policy": "always"}, "approval_policy"),
        ({"approval_policy": {"granular": "yes"}}, "granular"),
        (
            {"approval_policy": {"granular": {"rules": True, "sandbox_approval": True}}},
            "missing keys",
        ),
        (
            {
                "approval_policy": {
                    "granular": {
                        "mcp_elicitations": True,
                        "rules": True,
                        "sandbox_approval": True,
                        "bogus": True,
                    }
                }
            },
            "unknown keys",
        ),
        (
            {
                "approval_policy": {
                    "granular": {
                        "mcp_elicitations": "yes",
                        "rules": True,
                        "sandbox_approval": True,
                    }
                }
            },
            "must be a boolean",
        ),
        ({"model": ""}, "model"),
        ({"model_provider": " "}, "model_provider"),
        ({"effort": ""}, "effort"),
        ({"thread_name": ""}, "thread_name"),
        ({"thread_source": ""}, "thread_source"),
        ({"config_overrides": []}, "config_overrides"),
        ({"mcp_servers": "bad"}, "mcp_servers"),
        (
            {"mcp_servers": [{"name": "x", "command": "python"}, {"name": "X", "command": "python"}]},
            "duplicate MCP server name",
        ),
        ({"fork_session": "maybe"}, "fork_session"),
        ({"ephemeral": "perhaps"}, "ephemeral"),
        ({"require_tool_approval": "maybe"}, "require_tool_approval"),
        ({"output_schema": []}, "output_schema"),
        ({"chatgpt_auth_provider": "not-callable"}, "chatgpt_auth_provider"),
        ({"request_timeout_s": 0}, "request_timeout_s"),
        ({"request_timeout_s": True}, "request_timeout_s"),
        ({"close_timeout_s": -1}, "close_timeout_s"),
        ({"event_buffer_capacity": 0}, "event_buffer_capacity"),
        ({"event_buffer_capacity": True}, "event_buffer_capacity"),
    ],
)
def test_invalid_config_is_rejected(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        CodexConfig.from_mapping(overrides)
