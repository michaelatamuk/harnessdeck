"""Per-harness setup profiles for the generic examples.

The example scripts stay harness-neutral. This is the only place where the
small differences between harnesses live: credentials/model config, default
prompts, and the native openJiuwen rail needed to exercise the host user-input
handler in ``user_input.py``.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harnessdeck import McpServerSpec
from harnessdeck.harnesses.openjiuwen import OpenJiuwenLogging

from .tools import make_add_tool, make_deploy_tool, make_record_color_tool

_OPENJIUWEN_ENV = ("OPENJIUWEN_MODEL_NAME", "OPENJIUWEN_API_KEY", "OPENJIUWEN_API_BASE")


@dataclass(frozen=True, slots=True)
class ExampleScenario:
    """Keyword arguments for ``Runtime.open`` plus the prompts to run."""

    open_kwargs: dict[str, Any]
    prompts: tuple[str, ...] = ()


def _openjiuwen_logging() -> None:
    OpenJiuwenLogging.apply(console_logs=False)


def _openjiuwen_config(**overrides: Any) -> dict[str, Any]:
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


def _openjiuwen_model_ids() -> list[str]:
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

    class _AskUserRail(AgentRail):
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


def quickstart_scenario(harness: str) -> ExampleScenario:
    if harness == "openjiuwen":
        return ExampleScenario(
            open_kwargs={
                "config": _openjiuwen_config(system_prompt="Answer briefly and exactly."),
                "instructions": "Reply with exactly the words: Hello from HarnessDeck.",
            },
            prompts=("Say hello.",),
        )
    return ExampleScenario(open_kwargs={}, prompts=("hello HarnessDeck",))


def tools_scenario(harness: str) -> ExampleScenario:
    if harness == "openjiuwen":
        return ExampleScenario(
            open_kwargs={
                "config": _openjiuwen_config(
                    max_iterations=4,
                    system_prompt=(
                        "Use the add tool for arithmetic and reply briefly. "
                        "You MUST call the add tool instead of computing the sum yourself."
                    ),
                ),
                "instructions": "Use the add tool for arithmetic and reply briefly.",
                "tools": [make_add_tool()],
            },
            prompts=("Use the add tool to compute 12 + 30. Reply with just the number.",),
        )
    return ExampleScenario(
        open_kwargs={"tools": [make_add_tool()]},
        prompts=('tool:add {"a": 12, "b": 30}',),
    )


def approvals_scenario(harness: str, *, approvals: Any) -> ExampleScenario:
    if harness == "openjiuwen":
        return ExampleScenario(
            open_kwargs={
                "config": _openjiuwen_config(
                    allowed_tools=["deploy"],
                    require_tool_approval=True,
                    max_iterations=4,
                    system_prompt=(
                        "You are a release assistant. You MUST call the deploy tool for every "
                        "deployment request; never answer without calling it."
                    ),
                ),
                "instructions": "Use the deploy tool for every deployment request.",
                "tools": [make_deploy_tool()],
                "approvals": approvals,
            },
            prompts=(
                "Use the deploy tool to deploy to the staging environment.",
                "Use the deploy tool to deploy to the production environment.",
            ),
        )
    return ExampleScenario(
        open_kwargs={"tools": [make_deploy_tool()], "approvals": approvals},
        prompts=(
            'tool:deploy {"approval": true, "target": "staging"}',
            'tool:deploy {"approval": true, "target": "production"}',
        ),
    )


def user_input_scenario(harness: str, *, user_inputs: Any) -> ExampleScenario:
    if harness == "openjiuwen":
        config = _openjiuwen_config(
            max_iterations=4,
            system_prompt=(
                "You are a color assistant. You MUST call the record_color tool when "
                "asked to record a favorite color."
            ),
        )
        _openjiuwen_logging()
        config["rails"] = [_ask_user_rail()]
        return ExampleScenario(
            open_kwargs={
                "config": config,
                "instructions": "Use the record_color tool to record the user's favorite color.",
                "tools": [make_record_color_tool()],
                "user_inputs": user_inputs,
            },
            prompts=("Record my favorite color using the record_color tool.",),
        )
    return ExampleScenario(
        open_kwargs={"tools": [make_record_color_tool()], "user_inputs": user_inputs},
        prompts=("ask:What is your favorite color?",),
    )


def checkpoint_scenario(harness: str, *, temp_dir: Path) -> ExampleScenario:
    if harness == "openjiuwen":
        return ExampleScenario(
            open_kwargs={
                "config": _openjiuwen_config(
                    checkpoint_db_path=str(temp_dir / "checkpoints.db"),
                    max_iterations=4,
                ),
                "instructions": "Remember details the user asks you to remember.",
            },
            prompts=(
                "Remember this codeword exactly: COBALT-42. Reply with OK only.",
                "What was the codeword? Reply with the codeword only.",
            ),
        )
    return ExampleScenario(open_kwargs={}, prompts=("remember cobalt", "recall"))


def models_scenario(harness: str) -> ExampleScenario:
    if harness == "openjiuwen":
        config = _openjiuwen_config()
        config["models"] = _openjiuwen_model_ids()
        return ExampleScenario(
            open_kwargs={"config": config, "instructions": "Answer briefly."},
            prompts=("Which model are you?",),
        )
    return ExampleScenario(open_kwargs={}, prompts=("hello models",))


def mcp_scenario(harness: str, *, server_script: Path) -> ExampleScenario:
    spec = McpServerSpec.from_mapping(
        {
            "name": "example-add",
            "transport": "stdio",
            "command": [sys.executable, str(server_script)],
            "cwd": str(server_script.parent),
            "timeout_s": 30,
        }
    )
    if harness == "openjiuwen":
        return ExampleScenario(
            open_kwargs={
                "config": _openjiuwen_config(
                    max_iterations=5,
                    system_prompt=(
                        "Use the MCP add tool for arithmetic and answer briefly. "
                        "You MUST call the MCP tool instead of computing the sum yourself."
                    ),
                ),
                "instructions": "Use the MCP add tool for arithmetic and reply with just the number.",
                "mcp_servers": [spec],
            },
            prompts=(
                "Use the example-add MCP tool to compute 16 + 26. Reply with just the number.",
            ),
        )
    raise SystemExit(f"example profile missing for MCP harness {harness!r}")


__all__ = [
    "ExampleScenario",
    "approvals_scenario",
    "checkpoint_scenario",
    "mcp_scenario",
    "models_scenario",
    "quickstart_scenario",
    "tools_scenario",
    "user_input_scenario",
]
