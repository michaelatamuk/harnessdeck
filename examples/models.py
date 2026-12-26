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

from common import (
    add_harness_argument,
    openjiuwen_config,
    openjiuwen_model_ids,
    stream_and_print,
)

from harnessdeck import ModelSelection, Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()

    if args.harness == "openjiuwen":
        model_ids = openjiuwen_model_ids()
        if not model_ids:
            print("Set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE first.")
            raise SystemExit(2)
        config = openjiuwen_config(models=model_ids)
        instructions = "Answer briefly."
        prompt = "Which model are you?"
    else:
        config = None
        instructions = ""
        prompt = "hello models"

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="model-demo",
        workspace=".",
        instructions=instructions,
        config=config,
    ) as session:
        options = await session.list_models()
        print("available models:")
        for option in options:
            label = option.display_name or option.id
            print(f"  - {option.id} ({label})")

        current = options[0]
        target = options[-1]
        if target.id != current.id:
            await session.set_model(ModelSelection(model=target.id))
            print(f"selected model: {target.id}\n")
        else:
            print("only one model configured; set OPENJIUWEN_ALT_MODEL to demo switching\n")

        result = await stream_and_print(session, prompt)
        if result is not None:
            print(f"reported model: {result.metadata.get('model')}")


if __name__ == "__main__":
    asyncio.run(main())
