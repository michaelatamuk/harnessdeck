"""Stream a streamed mock turn with a tool event and a follow-up turn.

No model credentials are needed. Run from the repository root:

    python examples/mock_quickstart.py
"""

from __future__ import annotations

import asyncio

from _support import stream_and_print

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("mock", agent_name="mock-quickstart", workspace=".") as session:
        await stream_and_print(session, 'tool:echo {"value": 7}')
        await stream_and_print(session, "hello HarnessDeck")


if __name__ == "__main__":
    asyncio.run(main())
