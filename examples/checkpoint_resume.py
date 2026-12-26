"""Demonstrate checkpoint/resume across two harness cycles.

Run from the repository root:

    python examples/checkpoint_resume.py
"""

from __future__ import annotations

import asyncio

from harnessdeck import ResumePolicy, Runtime


async def main() -> None:
    runtime = Runtime()

    async with await runtime.open("mock", agent_name="memory-demo") as first:
        await first.run("remember cobalt")
        checkpoint = await first.export_checkpoint()

    assert checkpoint is not None
    print(f"checkpoint: provider={checkpoint.provider} sequence={checkpoint.sequence}")

    async with await runtime.open(
        "mock",
        checkpoint=checkpoint,
        resume_policy=ResumePolicy.REQUIRE,
    ) as resumed:
        result = await resumed.run("recall")
        print(f"resumed answer: {result.final_text}")
        print(f"native session: {resumed.native_session_id}")


if __name__ == "__main__":
    asyncio.run(main())
