"""openJiuwen-specific: native tool + allowlist + host approval gate.

This is the adapter-specific counterpart to the general ``approvals.py``
example. It builds a native openJiuwen ``LocalFunction`` tool, allows only that
tool, and routes every call through a host ``ApprovalHandler``.

Requires OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY, OPENJIUWEN_API_BASE and the
optional openjiuwen extra. Run from the repository root:

    python examples/openjiuwen/native_tools.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import (
    make_native_add_tool,
    openjiuwen_config,
    prepare_openjiuwen_logging,
    stream_and_print,
)

from harnessdeck import ApprovalRequest, ApprovalResponse, Runtime


async def approve(request: ApprovalRequest) -> ApprovalResponse:
    print(f"  [approval] {request.tool_name} {dict(request.arguments)}")
    return ApprovalResponse(request_id=request.request_id, approved=True, reason="example approval")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()

    prepare_openjiuwen_logging()
    config = openjiuwen_config(
        tools=[make_native_add_tool()],
        allowed_tools=["add"],
        require_tool_approval=True,
        max_iterations=4,
        system_prompt=(
            "Use the add tool for arithmetic and reply briefly. "
            "You MUST call the add tool instead of computing the sum yourself."
        ),
    )
    runtime = Runtime()
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-native-tools",
        workspace=".",
        instructions="Use the add tool for arithmetic and reply briefly.",
        config=config,
        approvals=approve,
    ) as session:
        await stream_and_print(session, "Use the add tool to compute 12 + 30.")


if __name__ == "__main__":
    asyncio.run(main())
