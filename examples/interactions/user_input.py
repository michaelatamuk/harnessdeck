"""Show host user-input requests through the public Runtime API.

Works with either harness:

    python examples/interactions/user_input.py
    python examples/interactions/user_input.py --harness openjiuwen

The example script only supplies a host ``UserInputHandler``; the adapter-owned
setup profile supplies the harness-specific way to trigger a user question.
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
    make_record_color_tool,
    stream_and_print,
)

from harnessdeck import Runtime, UserInputRequest, UserInputResponse


async def answer(request: UserInputRequest) -> UserInputResponse:
    if request.questions:
        question = str(request.questions[0].get("question", request.prompt))
        print(f"  [user input] {question} -> blue")
        return UserInputResponse(request_id=request.request_id, answers={question: "blue"})
    print(f"  [user input] {request.prompt} -> blue")
    return UserInputResponse(request_id=request.request_id, text="blue")


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()
    scenario = load_scenario(
        runtime,
        args.harness,
        "user_input",
        user_inputs=answer,
        tool=make_record_color_tool(),
    )

    async with await runtime.open(
        args.harness,
        agent_name="user-input-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        for prompt in scenario.prompts:
            await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
