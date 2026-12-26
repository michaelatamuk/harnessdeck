"""Show host user-input requests through the public Runtime API.

Works with either harness:

    python examples/user_input.py
    python examples/user_input.py --harness openjiuwen

The mock harness uses its ``ask:`` prompt command; openJiuwen uses a native
``record_color`` tool and a small rail that raises an ``ask_user`` interrupt.
Both reach the same host ``UserInputHandler``.
"""

from __future__ import annotations

import argparse
import asyncio

from common import (
    add_harness_argument,
    make_ask_user_interrupt_rail,
    make_record_color_tool,
    openjiuwen_config,
    prepare_openjiuwen_logging,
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
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()

    if args.harness == "openjiuwen":
        prepare_openjiuwen_logging()
        config = openjiuwen_config(
            tools=[make_record_color_tool()],
            rails=[make_ask_user_interrupt_rail()],
            max_iterations=4,
            system_prompt=(
                "You are a color assistant. You MUST call the record_color tool when "
                "asked to record a favorite color."
            ),
        )
        instructions = "Use the record_color tool to record the user's favorite color."
        prompt = "Record my favorite color using the record_color tool."
    else:
        config = None
        instructions = ""
        prompt = "ask:What is your favorite color?"

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="user-input-demo",
        workspace=".",
        instructions=instructions,
        config=config,
        user_inputs=answer,
    ) as session:
        await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
