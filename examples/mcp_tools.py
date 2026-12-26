"""Mount a stdio MCP server and call its tool with any MCP-capable harness.

MCP is a shared HarnessDeck capability (`Capability.MCP_TOOLS`), not an
openJiuwen-only feature. The example discovers registered harnesses that
advertise MCP tools and offers only those for ``--harness`` (currently
``openjiuwen``). It launches the generic FastMCP server shared under
``examples/servers/mcp_add_server.py``.

    python examples/mcp_tools.py
    python examples/mcp_tools.py --harness openjiuwen
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from common import (
    add_capable_harness_argument,
    capable_harnesses,
    openjiuwen_config,
    prepare_openjiuwen_logging,
    stream_and_print,
)

from harnessdeck import Capability, McpServerSpec, Runtime


async def main() -> None:
    runtime = Runtime()
    available = capable_harnesses(runtime, Capability.MCP_TOOLS)
    parser = argparse.ArgumentParser(description=__doc__)
    add_capable_harness_argument(parser, available, capability_label="MCP tools")
    args = parser.parse_args()

    server_script = Path(__file__).resolve().parent / "servers" / "mcp_add_server.py"
    mcp_server = McpServerSpec.from_mapping(
        {
            "name": "example-add",
            "transport": "stdio",
            "command": [sys.executable, str(server_script)],
            "cwd": str(server_script.parent),
            "timeout_s": 30,
        }
    )
    if args.harness == "openjiuwen":
        prepare_openjiuwen_logging()
        config = openjiuwen_config(
            max_iterations=5,
            system_prompt=(
                "Use the MCP add tool for arithmetic and answer briefly. "
                "You MUST call the MCP tool instead of computing the sum yourself."
            ),
        )
        instructions = "Use the MCP add tool for arithmetic and reply with just the number."
        prompt = "Use the example-add MCP tool to compute 16 + 26. Reply with just the number."
    else:  # pragma: no cover - future MCP-capable adapters add their profile here
        raise SystemExit(f"example profile missing for MCP harness {args.harness!r}")

    async with await runtime.open(
        args.harness,
        agent_name="mcp-tools-demo",
        workspace=".",
        instructions=instructions,
        config=config,
        mcp_servers=[mcp_server],
    ) as session:
        await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
