"""Mount a stdio MCP server and call its tool with any MCP-capable harness.

MCP is a shared HarnessDeck capability (`Capability.MCP_TOOLS`), not an
openJiuwen-only feature. The example discovers registered harnesses that
advertise MCP tools and offers only those for ``--harness`` (currently
``openjiuwen``). It launches the generic FastMCP server shared under
``examples/servers/mcp_add_server.py`` and passes one portable
``McpServerSpec`` through ``Runtime.open(mcp_servers=...)``.

    python examples/mcp_tools.py
    python examples/mcp_tools.py --harness openjiuwen
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from common import add_capable_harness_argument, capable_harnesses, stream_and_print
from common.profiles import mcp_scenario

from harnessdeck import Capability, Runtime


async def main() -> None:
    runtime = Runtime()
    available = capable_harnesses(runtime, Capability.MCP_TOOLS)
    parser = argparse.ArgumentParser(description=__doc__)
    add_capable_harness_argument(parser, available, capability_label="MCP tools")
    args = parser.parse_args()

    server_script = Path(__file__).resolve().parent / "servers" / "mcp_add_server.py"
    scenario = mcp_scenario(args.harness, server_script=server_script)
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
