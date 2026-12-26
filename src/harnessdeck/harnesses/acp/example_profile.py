"""Scenario setup owned by the generic ACP adapter for the generic examples."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from harnessdeck import McpServerSpec


def _parse_json_string_list(raw: str, name: str) -> list[str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        print(f"{name} must be a JSON array of strings.", file=sys.stderr)
        raise SystemExit(2) from None
    if not isinstance(parsed, list) or any(not isinstance(item, str) for item in parsed):
        print(f"{name} must be a JSON array of strings.", file=sys.stderr)
        raise SystemExit(2)
    return parsed


def _config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {}
    command_raw = os.getenv("ACP_COMMAND", "").strip()
    if command_raw:
        config["acp_command"] = tuple(_parse_json_string_list(command_raw, "ACP_COMMAND"))
    else:
        acp_bin = os.getenv("ACP_BIN", "").strip()
        if not acp_bin:
            print("Missing ACP_BIN or ACP_COMMAND for the ACP examples.", file=sys.stderr)
            print(
                "Set ACP_BIN (optionally ACP_ARGS as a JSON string array), "
                "or ACP_COMMAND as a JSON argv array.",
                file=sys.stderr,
            )
            raise SystemExit(2)
        config["acp_bin"] = acp_bin
        args_raw = os.getenv("ACP_ARGS", "").strip()
        if args_raw:
            config["acp_args"] = tuple(_parse_json_string_list(args_raw, "ACP_ARGS"))
    config.update(overrides)
    return config


def scenario(name: str, **options: Any) -> dict[str, Any]:
    """Return ``Runtime.open`` kwargs and prompts for one example scenario."""

    if name == "quickstart":
        return {
            "open_kwargs": {
                "config": _config(),
                "instructions": "Reply with exactly the words: Hello from HarnessDeck.",
            },
            "prompts": ("Say hello.",),
        }
    if name == "tools":
        raise ValueError(
            "acp does not support portable HostTools; use the ACP agent's own tools "
            "or the MCP example"
        )
    if name == "approvals":
        raise ValueError(
            "acp permissions apply to agent-executed tools; the generic portable "
            "deploy HostTool example is not wired for ACP"
        )
    if name == "user_input":
        raise ValueError(
            "acp elicitation is agent-driven; the generic record_color HostTool "
            "example is not wired for ACP"
        )
    if name == "checkpoint":
        return {
            "open_kwargs": {
                "config": _config(),
                "instructions": "Remember details the user asks you to remember.",
            },
            "prompts": (
                "Remember this codeword exactly: COBALT-42. Reply with OK only.",
                "What was the codeword? Reply with the codeword only.",
            ),
        }
    if name == "models":
        raise ValueError(
            "acp does not expose a portable runtime model discovery or selection API; "
            "configure the agent's own model options"
        )
    if name == "turn_control":
        long_prompt = (
            "Write a detailed 20-step checklist for shipping a software release. "
            "Put each step on its own line."
        )
        return {
            "open_kwargs": {
                "config": _config(),
                "instructions": "Follow the user request carefully and answer in the requested format.",
            },
            "prompts": (
                long_prompt,
                "Keep it to two short lines and include the marker STEERED-OK.",
                long_prompt,
                long_prompt,
            ),
        }
    if name == "mcp":
        server_script = Path(options["server_script"])
        spec = McpServerSpec.from_mapping(
            {
                "name": "example-add",
                "transport": "stdio",
                "command": [sys.executable, str(server_script)],
            }
        )
        return {
            "open_kwargs": {
                "config": _config(),
                "instructions": "Use the MCP add tool for arithmetic and reply with just the number.",
                "mcp_servers": [spec],
            },
            "prompts": (
                "Use the example-add MCP tool to compute 16 + 26. Reply with just the number.",
            ),
        }
    raise KeyError(f"unknown example scenario: {name!r}")


__all__ = ["scenario"]
