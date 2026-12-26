"""Run a real openJiuwen tool call through HarnessDeck with host approval.

Requires OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE in
the environment and the optional openjiuwen extra installed. Run from the
repository root:

    python examples/openjiuwen_tool_agent.py
"""

from __future__ import annotations

import asyncio
from typing import Any

from _support import openjiuwen_config, stream_and_print

from harnessdeck import ApprovalRequest, ApprovalResponse, Runtime
from harnessdeck.harnesses.openjiuwen import OpenJiuwenLogging


def make_add_tool() -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="add",
        description="Add two numbers and return their sum.",
        input_params={
            "type": "object",
            "properties": {
                "a": {"type": "number", "description": "First addend"},
                "b": {"type": "number", "description": "Second addend"},
            },
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


async def approve(request: ApprovalRequest) -> ApprovalResponse:
    print(f"  [approval] {request.tool_name} {dict(request.arguments)}")
    return ApprovalResponse(request_id=request.request_id, approved=True, reason="example approval")


async def main() -> None:
    # Building native tools imports openJiuwen before the harness opens. Route
    # its process-global logs away from stdout first so the transcript stays clean.
    OpenJiuwenLogging.apply(console_logs=False)
    config = openjiuwen_config(
        tools=[make_add_tool()],
        allowed_tools=["add"],
        require_tool_approval=True,
        max_iterations=4,
    )
    runtime = Runtime()
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-tool-demo",
        workspace=".",
        instructions="Use the add tool for arithmetic and reply briefly.",
        config=config,
        approvals=approve,
    ) as session:
        await stream_and_print(session, "Use the add tool to compute 12 + 30.")


if __name__ == "__main__":
    asyncio.run(main())
