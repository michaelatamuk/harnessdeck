"""Scenario setup owned by the Claude adapter for the generic examples."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from harnessdeck import McpServerSpec


def _config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {}
    model = os.getenv("CLAUDE_MODEL", "").strip()
    if model:
        config["model"] = model
    config_dir = os.getenv("CLAUDE_CONFIG_DIR", "").strip()
    if config_dir:
        config["claude_config_dir"] = config_dir
    config.update(overrides)
    return config


def _model_ids() -> list[str]:
    primary = os.getenv("CLAUDE_MODEL", "").strip()
    if not primary:
        print("Missing CLAUDE_MODEL for the Claude model_control example.", file=sys.stderr)
        print("Set CLAUDE_MODEL (and optionally CLAUDE_ALT_MODEL) first.", file=sys.stderr)
        raise SystemExit(2)
    alt = os.getenv("CLAUDE_ALT_MODEL", "").strip()
    return [primary, alt] if alt and alt != primary else [primary]


def scenario(name: str, **options: Any) -> dict[str, Any]:
    """Return ``Runtime.open`` kwargs and prompts for one example scenario."""

    if name == "quickstart":
        return {
            "open_kwargs": {
                "config": _config(system_prompt="Answer briefly and exactly."),
                "instructions": "Reply with exactly the words: Hello from HarnessDeck.",
            },
            "prompts": ("Say hello.",),
        }
    if name == "tools":
        return {
            "open_kwargs": {
                "config": _config(
                    max_turns=4,
                    system_prompt=(
                        "Use the add tool for arithmetic and reply briefly. "
                        "You MUST call the add tool instead of computing the sum yourself."
                    ),
                ),
                "instructions": "Use the add tool for arithmetic and reply briefly.",
                "tools": [options["tool"]],
            },
            "prompts": ("Use the add tool to compute 12 + 30. Reply with just the number.",),
        }
    if name == "approvals":
        return {
            "open_kwargs": {
                "config": _config(
                    require_tool_approval=True,
                    max_turns=4,
                    system_prompt=(
                        "You are a release assistant. You MUST call the deploy tool for every "
                        "deployment request; never answer without calling it."
                    ),
                ),
                "instructions": "Use the deploy tool for every deployment request.",
                "tools": [options["tool"]],
                "approvals": options["approvals"],
            },
            "prompts": (
                "Use the deploy tool to deploy to the staging environment.",
                "Use the deploy tool to deploy to the production environment.",
            ),
        }
    if name == "user_input":
        raise ValueError("claude adapter does not support the user_input example")
    if name == "checkpoint":
        return {
            "open_kwargs": {
                "config": _config(max_turns=4),
                "instructions": "Remember details the user asks you to remember.",
            },
            "prompts": (
                "Remember this codeword exactly: COBALT-42. Reply with OK only.",
                "What was the codeword? Reply with the codeword only.",
            ),
        }
    if name == "models":
        config = _config()
        config["models"] = _model_ids()
        return {
            "open_kwargs": {"config": config, "instructions": "Answer briefly."},
            "prompts": ("Which model are you?",),
        }
    if name == "turn_control":
        long_prompt = (
            "Write a detailed 20-step checklist for shipping a software release. "
            "Put each step on its own line."
        )
        return {
            "open_kwargs": {
                "config": _config(max_turns=4),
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
                "config": _config(
                    max_turns=5,
                    system_prompt=(
                        "Use the MCP add tool for arithmetic and answer briefly. "
                        "You MUST call the MCP tool instead of computing the sum yourself."
                    ),
                ),
                "instructions": "Use the MCP add tool for arithmetic and reply with just the number.",
                "mcp_servers": [spec],
            },
            "prompts": (
                "Use the example-add MCP tool to compute 16 + 26. Reply with just the number.",
            ),
        }
    raise KeyError(f"unknown example scenario: {name!r}")


__all__ = ["scenario"]
