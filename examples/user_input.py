"""Show host user-input requests through the public Runtime API.

Works with either harness:

    python examples/user_input.py
    python examples/user_input.py --harness openjiuwen

The example script only supplies a host ``UserInputHandler``. The harness setup
profile supplies the mock ``ask:`` prompt or the native openJiuwen tool/rail
that raises an ``ask_user`` interrupt.
"""

from __future__ import annotations

import argparse
import asyncio

from common import add_harness_argument, stream_and_print
from common.profiles import user_input_scenario

from harnessdeck import Runtime, UserInputRequest, UserInputResponse


async def answer(request: UserInputRequest) -> UserInputResponse:
    if request.questions:
        question = str(request.questions[0].get("question", request.prompt))
        print(f"  [user input] {question} -> blue")
        return UserInputResponse(request_id=request.request_id, answers={question: "blue"})
    print(f"  [user input] {request.prompt} -> blue")
    return UserInputResponse(request_id=request.request_id, text="blue")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()
    scenario = user_input_scenario(args.harness, user_inputs=answer)

    runtime = Runtime()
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
