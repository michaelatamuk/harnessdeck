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

from common import add_harness_argument, stream_and_print
from common.profiles import quickstart_scenario

from harnessdeck import Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()
    scenario = quickstart_scenario(args.harness)

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="quickstart",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        for prompt in scenario.prompts:
            await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
