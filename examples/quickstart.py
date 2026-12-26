"""Run one streamed turn through the public Runtime API with any harness.

Defaults to the built-in mock harness (no credentials required). Pass
``--harness openjiuwen`` to use a real openJiuwen model instead; that requires
the optional extra and the OPENJIUWEN_* environment variables.

    python examples/quickstart.py
    python examples/quickstart.py --harness openjiuwen
"""

from __future__ import annotations

import argparse
import asyncio

from common import add_harness_argument, openjiuwen_config, stream_and_print

from harnessdeck import Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()

    if args.harness == "openjiuwen":
        config = openjiuwen_config(system_prompt="Answer briefly and exactly.")
        instructions = "Reply with exactly the words: Hello from HarnessDeck."
        prompt = "Say hello."
    else:
        config = None
        instructions = ""
        prompt = "hello HarnessDeck"

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="quickstart",
        workspace=".",
        instructions=instructions,
        config=config,
    ) as session:
        await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
