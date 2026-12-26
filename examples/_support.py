"""Small shared helpers so every HarnessDeck example reads the same way.

These helpers are intentionally thin: examples call the public Runtime API and
only share output formatting plus the openJiuwen environment check.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from harnessdeck import (
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    RuntimeSession,
    ToolEvent,
    TurnLifecycle,
)

OPENJIUWEN_ENV = ("OPENJIUWEN_MODEL_NAME", "OPENJIUWEN_API_KEY", "OPENJIUWEN_API_BASE")


def openjiuwen_config(**overrides: Any) -> dict[str, Any]:
    """Build openJiuwen adapter config from OPENJIUWEN_* variables.

    The API key is read only from the environment and never printed.
    """

    missing = [name for name in OPENJIUWEN_ENV if not os.getenv(name)]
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


def _print_tool_event(payload: ToolEvent) -> None:
    if payload.phase is LifecyclePhase.STARTED:
        print(f"\n  [tool started] {payload.name} {dict(payload.arguments or {})}")
    elif payload.phase is LifecyclePhase.COMPLETED:
        print(f"  [tool completed] {payload.name}: {payload.result!r}")
    elif payload.phase is LifecyclePhase.FAILED:
        print(f"  [tool failed] {payload.name}: {payload.error}")


async def stream_and_print(session: RuntimeSession, prompt: str) -> None:
    """Send one prompt and print a compact, uniform turn transcript."""

    receipt = await session.send(prompt)
    print(f"user> {prompt}")
    answer_started = False
    async for envelope in session.turn_events(receipt.turn_id):
        payload = envelope.payload
        if isinstance(payload, OutputEvent):
            if payload.channel is OutputChannel.ANSWER and payload.operation is OutputOperation.DELTA:
                if not answer_started:
                    print("assistant> ", end="", flush=True)
                    answer_started = True
                print(payload.content, end="", flush=True)
        elif isinstance(payload, ToolEvent):
            _print_tool_event(payload)
        elif isinstance(payload, TurnLifecycle) and payload.result is not None:
            result = payload.result
            if not answer_started and result.final_text:
                print(f"assistant> {result.final_text}", end="")
            print()
            print(
                f"  [{payload.phase.value}] usage={result.usage.total_tokens} tokens "
                f"duration={result.duration_ms} ms"
            )
            if result.error is not None:
                print(f"  error: {result.error.code}: {result.error.message}")
    print()
