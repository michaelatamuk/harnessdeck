"""Scenario setup owned by the DeepSeek Harness adapter for the generic examples."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from harnessdeck import McpServerSpec


def _dsh_home(temp_dir: Path | None = None) -> str:
    if temp_dir is not None:
        path = Path(temp_dir) / "dsh-home"
        path.mkdir(parents=True, exist_ok=True)
        return str(path)
    raw = os.getenv("DSH_HOME", "").strip()
    if not raw:
        print("Missing DSH_HOME for the DeepSeek Harness examples.", file=sys.stderr)
        print(
            "Set DSH_HOME to an explicit directory for persisted DSH session state first.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    path = Path(raw).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def _config(temp_dir: Path | None = None, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {"dsh_home": _dsh_home(temp_dir)}
    provider = os.getenv("DEEPSEEK_PROVIDER", "").strip()
    if provider:
        config["provider"] = provider
    model = os.getenv("DEEPSEEK_MODEL", "").strip()
    if model:
        config["model"] = model
    effort = os.getenv("DEEPSEEK_REASONING_EFFORT", "").strip()
    if effort:
        config["reasoning_effort"] = effort
    dsh_bin = os.getenv("DSH_BIN", "").strip()
    if dsh_bin:
        config["dsh_bin"] = dsh_bin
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
            "deepseek does not support portable HostTools; use the MCP example for tools"
        )
    if name == "approvals":
        raise ValueError(
            "deepseek approvals apply to native DSH tools configured by the DSH profile; "
            "the generic portable deploy HostTool example is not wired for DeepSeek"
        )
    if name == "user_input":
        raise ValueError(
            "deepseek user input is answered through native DSH question tools configured "
            "by the DSH profile; the generic record_color HostTool example is not wired "
            "for DeepSeek"
        )
    if name == "checkpoint":
        return {
            "open_kwargs": {
                "config": _config(temp_dir=options.get("temp_dir")),
                "instructions": "Remember details the user asks you to remember.",
            },
            "prompts": (
                "Remember this codeword exactly: COBALT-42. Reply with OK only.",
                "What was the codeword? Reply with the codeword only.",
            ),
        }
    if name == "models":
        raise ValueError(
            "deepseek does not support runtime model discovery or selection; "
            "set provider, model, and reasoning_effort in adapter config"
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
