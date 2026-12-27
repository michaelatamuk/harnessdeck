"""Discover and select models through the public Runtime API.

Works with either harness:

    python examples/basics/model_control.py
    python examples/basics/model_control.py --harness openjiuwen

The mock harness exposes ``mock-fast`` and ``mock-smart``. openJiuwen lists
OPENJIUWEN_MODEL_NAME plus optional OPENJIUWEN_ALT_MODEL (set it to demonstrate
switching). The example only selects a model id when more than one is available.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _shared import add_harness_argument, load_scenario, stream_and_print

from harnessdeck import ModelSelection, Runtime


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()
    scenario = load_scenario(runtime, args.harness, "models")

    async with await runtime.open(
        args.harness,
        agent_name="model-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        options = await session.list_models()
        print("available models:")
        for option in options:
            print(f"  - {option.id} ({option.display_name or option.id})")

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
