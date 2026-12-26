"""Mount a stdio MCP server and call its tool with any MCP-capable harness.

The example discovers registered harnesses that advertise
``Capability.MCP_TOOLS`` and offers only those for ``--harness`` (currently
``openjiuwen``). It launches the shared FastMCP server next to this script and
passes one portable ``McpServerSpec`` through ``Runtime.open(mcp_servers=...)``.

    python examples/mcp/mcp_tools.py
    python examples/mcp/mcp_tools.py --harness openjiuwen
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _shared import (
    add_capable_harness_argument,
    capable_harnesses,
    load_scenario,
    stream_and_print,
)

from harnessdeck import Capability, Runtime


async def main() -> None:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    available = capable_harnesses(runtime, Capability.MCP_TOOLS)
    add_capable_harness_argument(parser, available, capability_label="MCP tools")
    args = parser.parse_args()
    scenario = load_scenario(
        runtime,
        args.harness,
        "mcp",
        server_script=Path(__file__).with_name("mcp_add_server.py"),
    )

    async with await runtime.open(
        args.harness,
        agent_name="mcp-tools-demo",
        workspace=".",
        **scenario.open_kwargs,
    ) as session:
        for prompt in scenario.prompts:
            await stream_and_print(session, prompt)


if __name__ == "__main__":
    asyncio.run(main())
