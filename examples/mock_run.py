"""Stream one mock turn through the public Runtime API.

Run from the repository root:

    python examples/mock_run.py
"""

from __future__ import annotations

import asyncio

from harnessdeck import OutputEvent, Runtime, ToolEvent, TurnLifecycle


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("mock", agent_name="example", workspace=".") as session:
        receipt = await session.send('tool:echo {"value": 7}')
        async for envelope in session.turn_events(receipt.turn_id):
            payload = envelope.payload
            if isinstance(payload, OutputEvent) and payload.operation.value == "delta":
                print(payload.content, end="", flush=True)
            elif isinstance(payload, ToolEvent):
                print(f"\n[tool:{payload.phase.value}] {payload.name}", flush=True)
            elif isinstance(payload, TurnLifecycle) and payload.result is not None:
                print(f"\nfinished: {payload.result.status.value} ({payload.result.duration_ms} ms)")


if __name__ == "__main__":
    asyncio.run(main())
