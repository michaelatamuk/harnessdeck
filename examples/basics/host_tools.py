"""Call a portable host tool through the public Runtime API with any harness.

Works with either harness:

    python examples/basics/host_tools.py
    python examples/basics/host_tools.py --harness openjiuwen

The same ``HostTool`` (``add``) is passed through ``Runtime.open(tools=[...])``
to every harness; only the adapter-owned setup profile differs.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _shared import (
    add_harness_argument,
    load_scenario,
    make_add_tool,
    stream_and_print,
)

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()
    scenario = load_scenario(runtime, args.harness, "tools", tool=make_add_tool())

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
