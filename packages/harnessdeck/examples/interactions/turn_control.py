"""Demonstrate steering, abort, and pause/resume when the harness supports them.

Works with any harness; each section is skipped when the selected adapter does
not advertise that capability:

    python examples/interactions/turn_control.py
    python examples/interactions/turn_control.py --harness openjiuwen

Mock supports all four operations (steer, graceful abort, pause/resume, force
abort). openJiuwen supports steer and graceful abort; pause/resume and force
abort are skipped automatically.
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
    stream_receipt,
)

from harnessdeck import AbortMode, Capability, DeliveryMode, Runtime


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()
    scenario = load_scenario(runtime, args.harness, "turn_control")
    steer_prompt, steer_text, abort_prompt, pause_prompt = scenario.prompts
    info = runtime.infos()[args.harness]

    async with await runtime.open(
        args.harness,
        agent_name="turn-control-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        if info.supports(Capability.STEER):
            print("== steer ==")
            receipt = await session.send(steer_prompt)
            print(f"user> {steer_prompt}")
            await session.send(steer_text, mode=DeliveryMode.STEER)
            print(f"user (steer)> {steer_text}")
            await stream_receipt(session, receipt)
        else:
            print("== steer: not supported by this harness ==\n")

        if info.supports(Capability.GRACEFUL_ABORT):
            print("== graceful abort ==")
            receipt = await session.send(abort_prompt)
            print(f"user> {abort_prompt}")
            await session.abort(mode=AbortMode.GRACEFUL)
            print("[abort requested: graceful]")
            await stream_receipt(session, receipt)
        else:
            print("== graceful abort: not supported by this harness ==\n")

        if info.supports(Capability.PAUSE_RESUME):
            print("== pause / resume ==")
            receipt = await session.send(pause_prompt)
            print(f"user> {pause_prompt}")
            await session.pause()
            print("[paused]")
            await asyncio.sleep(0.05)
            await session.resume()
            print("[resumed]")
            await stream_receipt(session, receipt)
        else:
            print("== pause / resume: not supported by this harness ==\n")

        if info.supports(Capability.FORCE_ABORT):
            print("== force abort ==")
            receipt = await session.send(abort_prompt)
            print(f"user> {abort_prompt}")
            await session.abort(mode=AbortMode.FORCE)
            print("[abort requested: force]")
            await stream_receipt(session, receipt)
        else:
            print("== force abort: not supported by this harness ==\n")


if __name__ == "__main__":
    asyncio.run(main())
