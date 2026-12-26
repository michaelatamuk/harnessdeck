"""Call a portable host tool through the public Runtime API with any harness.

Works with either harness:

    python examples/tools.py
    python examples/tools.py --harness openjiuwen

The same ``HostTool`` (``add``) is declared once and passed through
``Runtime.open(tools=[...])``. The mock harness uses its ``tool:`` prompt DSL;
openJiuwen bridges the same tool to a native openJiuwen tool automatically.
"""

from __future__ import annotations

import argparse
import asyncio

from common import add_harness_argument, stream_and_print
from common.profiles import tools_scenario

from harnessdeck import Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()
    scenario = tools_scenario(args.harness)

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="tools-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        for prompt in scenario.prompts:
            await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
