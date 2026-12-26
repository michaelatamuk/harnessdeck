"""Run a real openJiuwen ReActAgent through HarnessDeck.

Requires the optional extra and model configuration in the environment:

    python -m pip install -e ".[openjiuwen]"
    $env:OPENJIUWEN_MODEL_NAME = "your-model"
    $env:OPENJIUWEN_API_KEY = "sk-..."
    $env:OPENJIUWEN_API_BASE = "https://api.example.com/v1"
    python examples/openjiuwen_tool_agent.py
"""

from __future__ import annotations

import asyncio
import os
import sys

from harnessdeck import (
    OutputChannel,
    OutputEvent,
    OutputOperation,
    Runtime,
    TurnLifecycle,
)


def _make_add_tool():
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="add",
        description="Add two numbers and return their sum.",
        input_params={
            "type": "object",
            "properties": {
                "a": {"type": "number", "description": "First addend"},
                "b": {"type": "number", "description": "Second addend"},
            },
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


async def main() -> None:
    if not os.getenv("OPENJIUWEN_MODEL_NAME"):
        print(
            "Set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE first.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    runtime = Runtime()
    add_tool = _make_add_tool()
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-math-demo",
        workspace=".",
        instructions="Use the add tool for arithmetic and answer briefly.",
        config={"tools": [add_tool], "max_iterations": 4},
    ) as session:
        receipt = await session.send("Use the add tool to compute 12 + 30.")
        async for envelope in session.turn_events(receipt.turn_id):
            payload = envelope.payload
            if (
                isinstance(payload, OutputEvent)
                and payload.channel is OutputChannel.ANSWER
                and payload.operation is OutputOperation.DELTA
            ):
                print(payload.content, end="", flush=True)
            elif isinstance(payload, TurnLifecycle) and payload.result is not None:
                print(f"\n[{payload.phase.value}] {payload.result.final_text}")


if __name__ == "__main__":
    asyncio.run(main())
