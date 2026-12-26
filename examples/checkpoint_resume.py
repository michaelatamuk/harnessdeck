"""Persist and resume one native session across two harness cycles.

Works with either harness:

    python examples/checkpoint_resume.py
    python examples/checkpoint_resume.py --harness openjiuwen

The mock harness keeps sessions in memory; openJiuwen uses a temporary SQLite
checkpoint store created by its setup profile (requires OPENJIUWEN_* variables).
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path

from common import add_harness_argument, stream_and_print
from common.profiles import checkpoint_scenario

from harnessdeck import ResumePolicy, Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="harnessdeck-example-") as temp_dir:
        scenario = checkpoint_scenario(args.harness, temp_dir=Path(temp_dir))
        first_prompt, recall_prompt = scenario.prompts
        runtime = Runtime()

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


if __name__ == "__main__":
    asyncio.run(main())
