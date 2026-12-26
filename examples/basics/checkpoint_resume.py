"""Persist and resume one native session across two harness cycles.

Works with either harness:

    python examples/basics/checkpoint_resume.py
    python examples/basics/checkpoint_resume.py --harness openjiuwen

The mock harness keeps sessions in memory; openJiuwen uses a temporary SQLite
checkpoint store created by its adapter-owned setup profile. When the harness
advertises session deletion, the example deletes the saved session at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _shared import add_harness_argument, load_scenario, stream_and_print

from harnessdeck import Capability, ResumePolicy, Runtime


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="harnessdeck-example-") as temp_dir:
        scenario = load_scenario(runtime, args.harness, "checkpoint", temp_dir=Path(temp_dir))
        first_prompt, recall_prompt = scenario.prompts

        async with await runtime.open(
            args.harness,
            agent_name="checkpoint-demo",
            workspace=".",
            **scenario.open_kwargs,
        ) as first:
            await stream_and_print(first, first_prompt)
            checkpoint = await first.export_checkpoint()
            print(
                f"checkpoint: harness={checkpoint.harness if checkpoint else None} "
                f"sequence={checkpoint.sequence if checkpoint else None} "
                f"native_session={first.native_session_id}\n"
            )

        assert checkpoint is not None
        async with await runtime.open(
            args.harness,
            agent_name="checkpoint-demo",
            workspace=".",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
            **scenario.open_kwargs,
        ) as resumed:
            await stream_and_print(resumed, recall_prompt)
            print(f"resumed native_session={resumed.native_session_id}")
            if resumed.info.supports(Capability.DELETE_SESSION):
                await resumed.delete_session()
                print(
                    "session deleted; checkpoint:",
                    await resumed.export_checkpoint(),
                )


if __name__ == "__main__":
    asyncio.run(main())
