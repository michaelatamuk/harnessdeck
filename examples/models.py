"""Discover and select models through the public Runtime API.

Works with either harness:

    python examples/models.py
    python examples/models.py --harness openjiuwen

The mock harness exposes ``mock-fast`` and ``mock-smart``. openJiuwen lists
OPENJIUWEN_MODEL_NAME plus optional OPENJIUWEN_ALT_MODEL (set it to demonstrate
switching); it rejects reasoning-effort selection, so this example only selects
a model id.
"""

from __future__ import annotations

import argparse
import asyncio

from common import add_harness_argument, stream_and_print
from common.profiles import models_scenario

from harnessdeck import ModelSelection, Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()
    scenario = models_scenario(args.harness)

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="model-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        options = await session.list_models()
        print("available models:")
        for option in options:
            label = option.display_name or option.id
            print(f"  - {option.id} ({label})")

        if len(options) > 1:
            target = options[-1]
            await session.set_model(ModelSelection(model=target.id))
            print(f"selected model: {target.id}\n")
        else:
            print("only one model configured; skipping set_model demo\n")

        for prompt in scenario.prompts:
            result = await stream_and_print(session, prompt)
            if result is not None:
                print(f"reported model: {result.metadata.get('model')}")


if __name__ == "__main__":
    asyncio.run(main())
