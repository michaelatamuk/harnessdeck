"""Scenario setup owned by the Codex adapter for the generic examples."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from harnessdeck import McpServerSpec


def _config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {}
    model = os.getenv("CODEX_MODEL", "").strip()
    if model:
        config["model"] = model
    codex_bin = os.getenv("CODEX_BIN", "").strip()
    if codex_bin:
        config["codex_bin"] = codex_bin
    config.update(overrides)
    return config


def scenario(name: str, **options: Any) -> dict[str, Any]:
    """Return ``Runtime.open`` kwargs and prompts for one example scenario."""

    if name == "quickstart":
        return {
            "open_kwargs": {
                "config": _config(
                    developer_instructions="Answer briefly and exactly."
                ),
                "instructions": "Reply with exactly the words: Hello from HarnessDeck.",
            },
            "prompts": ("Say hello.",),
        }
    if name == "tools":
        return {
            "open_kwargs": {
                "config": _config(
                    developer_instructions=(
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
                    developer_instructions=(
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
        raise ValueError(
            "codex host user input is driven by Codex request_user_input tool calls; "
            "the generic record_color example is not wired for Codex"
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
        return {
            "open_kwargs": {"config": _config(), "instructions": "Answer briefly."},
            "prompts": ("Which model are you?",),
        }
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
                "config": _config(
                    developer_instructions=(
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
