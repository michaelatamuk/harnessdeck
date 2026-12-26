"""Persist and resume one native session across two harness cycles.

Defaults to the in-memory mock harness. Pass ``--harness openjiuwen`` to use a
real openJiuwen model with a temporary SQLite checkpoint store (requires the
OPENJIUWEN_* environment variables).

    python examples/checkpoint_resume.py
    python examples/checkpoint_resume.py --harness openjiuwen
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path
from typing import Any

from _support import openjiuwen_config, stream_and_print

from harnessdeck import ResumePolicy, Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harness", choices=("mock", "openjiuwen"), default="mock")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="harnessdeck-example-") as temp_dir:
        config: dict[str, Any] | None = None
        instructions = "Remember details the user asks you to remember."
        if args.harness == "openjiuwen":
            db_path = str(Path(temp_dir) / "checkpoints.db")
            config = openjiuwen_config(checkpoint_db_path=db_path, max_iterations=4)
            first_prompt = "Remember this codeword exactly: COBALT-42. Reply with OK only."
            recall_prompt = "What was the codeword? Reply with the codeword only."
        else:
            first_prompt = "remember cobalt"
            recall_prompt = "recall"

        runtime = Runtime()
        async with await runtime.open(
            args.harness,
            agent_name="checkpoint-demo",
            instructions=instructions if args.harness == "openjiuwen" else "",
            config=config,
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
            instructions=instructions if args.harness == "openjiuwen" else "",
            config=config,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        ) as resumed:
            await stream_and_print(resumed, recall_prompt)
            print(f"resumed native_session={resumed.native_session_id}")


if __name__ == "__main__":
    asyncio.run(main())
