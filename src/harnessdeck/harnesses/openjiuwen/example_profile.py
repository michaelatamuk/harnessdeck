"""Scenario setup owned by the openJiuwen adapter for the generic examples."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from harnessdeck import McpServerSpec

from .support.logging import OpenJiuwenLogging

_OPENJIUWEN_ENV = ("OPENJIUWEN_MODEL_NAME", "OPENJIUWEN_API_KEY", "OPENJIUWEN_API_BASE")


def _openjiuwen_logging() -> None:
    OpenJiuwenLogging.apply(console_logs=False)


def _config(**overrides: Any) -> dict[str, Any]:
    missing = [name for name in _OPENJIUWEN_ENV if not os.getenv(name)]
    if missing:
        print("Missing openJiuwen environment variables: " + ", ".join(missing), file=sys.stderr)
        print(
            "Set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE first.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    config: dict[str, Any] = {
        "model_name": os.environ["OPENJIUWEN_MODEL_NAME"],
        "model_provider": os.getenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI"),
        "api_key": os.environ["OPENJIUWEN_API_KEY"],
        "api_base": os.environ["OPENJIUWEN_API_BASE"],
        "verify_ssl": True,
    }
    config.update(overrides)
    return config


def _model_ids() -> list[str]:
    primary = os.environ.get("OPENJIUWEN_MODEL_NAME", "").strip()
    if not primary:
        return []
    alt = os.getenv("OPENJIUWEN_ALT_MODEL", "").strip()
    return [primary, alt] if alt and alt != primary else [primary]


def _ask_user_rail() -> Any:
    """Native openJiuwen rail that asks the host user a question."""

    from openjiuwen.core.runner.callback import AbortError
    from openjiuwen.core.single_agent.interrupt import InterruptRequest, ToolInterruptException
    from openjiuwen.core.single_agent.rail.base import AgentRail

    question = "What is your favorite color?"
    owner = "harnessdeck.examples.ask_user"

    class _AskUserRail(AgentRail):  # type: ignore[misc]
        priority = 90

        async def before_tool_call(self, ctx: Any) -> None:
            inputs = ctx.inputs
            if str(getattr(inputs, "tool_name", "")) != "record_color":
                return
            call = getattr(inputs, "tool_call", None)
            if call is None:
                return
            answer = ctx.extra.get("_resume_interrupt_answers", {}).get(call.id, {}).get(owner)
            if answer is None:
                request = InterruptRequest(
                    message=question,
                    interrupt_kind="ask_user",
                    interrupt_owner=owner,
                    metadata={
                        "questions": [
                            {"header": "Input", "question": question, "options": []}
                        ]
                    },
                )
                raise AbortError(
                    reason="ask_user interrupt",
                    cause=ToolInterruptException(request=request, tool_call=call),
                    is_error=False,
                )

    return _AskUserRail()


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
                    max_iterations=4,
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
                    allowed_tools=["deploy"],
                    require_tool_approval=True,
                    max_iterations=4,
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
        config = _config(
            max_iterations=4,
            system_prompt=(
                "You are a color assistant. You MUST call the record_color tool immediately. "
                "Never ask the user for their color in text; the record_color tool asks the user."
            ),
        )
        _openjiuwen_logging()
        config["rails"] = [_ask_user_rail()]
        return {
            "open_kwargs": {
                "config": config,
                "instructions": "Call the record_color tool immediately for every color request.",
                "tools": [options["tool"]],
                "user_inputs": options["user_inputs"],
            },
            "prompts": ("Record my favorite color by calling the record_color tool now.",),
        }
    if name == "checkpoint":
        temp_dir = Path(options["temp_dir"])
        return {
            "open_kwargs": {
                "config": _config(
                    checkpoint_db_path=str(temp_dir / "checkpoints.db"),
                    max_iterations=4,
                ),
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
                "config": _config(
                    max_iterations=4,
                    system_prompt="Follow the user request carefully and answer in the requested format.",
                ),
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
                "cwd": str(server_script.parent),
                "timeout_s": 30,
            }
        )
        return {
            "open_kwargs": {
                "config": _config(
                    max_iterations=5,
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
