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

from common import (
    add_harness_argument,
    make_add_tool,
    openjiuwen_config,
    prepare_openjiuwen_logging,
    stream_and_print,
)

from harnessdeck import Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()

    if args.harness == "openjiuwen":
        prepare_openjiuwen_logging()
        config = openjiuwen_config(
            max_iterations=4,
            system_prompt=(
                "Use the add tool for arithmetic and reply briefly. "
                "You MUST call the add tool instead of computing the sum yourself."
            ),
        )
        instructions = "Use the add tool for arithmetic and reply briefly."
        prompt = "Use the add tool to compute 12 + 30. Reply with just the number."
    else:
        config = None
        instructions = ""
        prompt = 'tool:add {"a": 12, "b": 30}'

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="tools-demo",
        workspace=".",
        instructions=instructions,
        config=config,
        tools=[make_add_tool()],
    ) as session:
        await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
