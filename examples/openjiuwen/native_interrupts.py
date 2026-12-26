"""openJiuwen-specific: native permission interrupt mapped to host approval.

A small native ``AgentRail`` raises an openJiuwen permission interrupt before
the tool runs. HarnessDeck asks the host ``ApprovalHandler``, keeps the same
turn alive, and resumes openJiuwen with the answer.

Requires OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY, OPENJIUWEN_API_BASE and the
optional openjiuwen extra. Run from the repository root:

    python examples/openjiuwen/native_interrupts.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import (
    make_deploy_tool,
    make_permission_interrupt_rail,
    openjiuwen_config,
    prepare_openjiuwen_logging,
    stream_and_print,
)

from harnessdeck import ApprovalRequest, ApprovalResponse, Runtime


async def approve(request: ApprovalRequest) -> ApprovalResponse:
    print(f"  [approval] native interrupt for {request.tool_name}: {request.reason!r}")
    return ApprovalResponse(request_id=request.request_id, approved=True, reason="example allow")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()

    prepare_openjiuwen_logging()
    config = openjiuwen_config(
        rails=[make_permission_interrupt_rail()],
        max_iterations=4,
        system_prompt=(
            "You are a release assistant. You MUST call the deploy tool for every "
            "deployment request; never answer without calling it."
        ),
    )
    runtime = Runtime()
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-native-interrupts",
        workspace=".",
        instructions="Use the deploy tool for every deployment request.",
        config=config,
        tools=[make_deploy_tool()],
        approvals=approve,
    ) as session:
        await stream_and_print(session, "Use the deploy tool to deploy to staging.")


if __name__ == "__main__":
    asyncio.run(main())
