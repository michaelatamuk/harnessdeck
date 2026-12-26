"""Show host approval allow and deny paths through the public Runtime API.

Works with either harness:

    python examples/approvals.py
    python examples/approvals.py --harness openjiuwen

The same portable ``HostTool`` (``deploy``) and the same host
``ApprovalHandler`` are used for both harnesses; only the harness setup profile
differs.
"""

from __future__ import annotations

import argparse
import asyncio

from common import add_harness_argument, stream_and_print
from common.profiles import approvals_scenario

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
    scenario = approvals_scenario(args.harness, approvals=decide)

    runtime = Runtime()
    async with await runtime.open(
        args.harness,
        agent_name="approval-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        for prompt in scenario.prompts:
            await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
