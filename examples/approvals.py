"""Show host approval allow and deny paths through the public Runtime API.

Works with either harness:

    python examples/approvals.py
    python examples/approvals.py --harness openjiuwen

The mock harness uses its small tool DSL; openJiuwen uses a native ``deploy``
tool plus the adapter's ``require_tool_approval`` gate. Both call the same host
``ApprovalHandler`` with ``{"target": ...}`` arguments.
"""

from __future__ import annotations

import argparse
import asyncio

from common import (
    add_harness_argument,
    make_deploy_tool,
    openjiuwen_config,
    prepare_openjiuwen_logging,
    stream_and_print,
)

from harnessdeck import ApprovalRequest, ApprovalResponse, Runtime


async def decide(request: ApprovalRequest) -> ApprovalResponse:
    target = request.arguments.get("target")
    approved = target != "production"
    print(f"  [approval] {request.tool_name} target={target!r} -> {'allow' if approved else 'deny'}")
    return ApprovalResponse(
        request_id=request.request_id,
        approved=approved,
        reason="example policy" if approved else "production changes need a human",
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser)
    args = parser.parse_args()

    if args.harness == "openjiuwen":
        prepare_openjiuwen_logging()
        config = openjiuwen_config(
            tools=[make_deploy_tool()],
            allowed_tools=["deploy"],
            require_tool_approval=True,
            max_iterations=4,
            system_prompt=(
                "You are a release assistant. You MUST call the deploy tool for every "
                "deployment request; never answer without calling it."
            ),
        )
        instructions = "Use the deploy tool for every deployment request."
        prompts = (
            "Use the deploy tool to deploy to the staging environment.",
            "Use the deploy tool to deploy to the production environment.",
        )
    else:
        config = None
        instructions = ""
        prompts = (
            'tool:deploy {"approval": true, "target": "staging"}',
            'tool:deploy {"approval": true, "target": "production"}',
        )

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="approval-demo",
        workspace=".",
        instructions=instructions,
        config=config,
        approvals=decide,
    ) as session:
        for prompt in prompts:
            await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
