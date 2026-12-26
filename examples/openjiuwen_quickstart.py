"""Stream one real openJiuwen turn through the public Runtime API.

Requires OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE in
the environment (and the optional extra installed). Run from the repository root:

    python examples/openjiuwen_quickstart.py
"""

from __future__ import annotations

import asyncio

from _support import openjiuwen_config, stream_and_print

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    config = openjiuwen_config(system_prompt="Answer briefly and exactly.")
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-quickstart",
        workspace=".",
        instructions="Reply with exactly the words: Hello from HarnessDeck.",
        config=config,
    ) as session:
        await stream_and_print(session, "Say hello.")


if __name__ == "__main__":
    asyncio.run(main())
