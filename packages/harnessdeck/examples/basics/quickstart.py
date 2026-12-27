"""Run one streamed turn through the public Runtime API with any harness.

Defaults to the built-in mock harness (no credentials required). Pass
``--harness openjiuwen`` to use a real openJiuwen model instead; that requires
the optional extra and the OPENJIUWEN_* environment variables.

    python examples/basics/quickstart.py
    python examples/basics/quickstart.py --harness openjiuwen
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _shared import add_harness_argument, load_scenario, stream_and_print

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()
    scenario = load_scenario(runtime, args.harness, "quickstart")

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
