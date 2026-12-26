"""Show host approval allow and deny paths through the public Runtime API.

Works with either harness:

    python examples/interactions/approvals.py
    python examples/interactions/approvals.py --harness openjiuwen

The same portable ``HostTool`` (``deploy``) and the same host
``ApprovalHandler`` are passed to every harness.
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
    make_deploy_tool,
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
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    args = parser.parse_args()
    scenario = load_scenario(
        runtime, args.harness, "approvals", approvals=decide, tool=make_deploy_tool()
    )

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
