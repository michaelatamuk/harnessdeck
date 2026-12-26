"""Show host approval allow and deny paths with the deterministic mock harness.

No model credentials are needed. Run from the repository root:

    python examples/mock_approvals.py
"""

from __future__ import annotations

import asyncio

from _support import stream_and_print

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
    async with await runtime.open("mock", agent_name="mock-approvals", approvals=decide) as session:
        await stream_and_print(
            session, 'tool:deploy {"approval": true, "target": "staging"}'
        )
        await stream_and_print(
            session, 'tool:delete {"approval": true, "target": "production"}'
        )


if __name__ == "__main__":
    asyncio.run(main())
