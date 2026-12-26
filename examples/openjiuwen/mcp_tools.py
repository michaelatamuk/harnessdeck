"""openJiuwen-specific: mount a stdio MCP server and call its tool.

The example starts ``examples/servers/mcp_add_server.py`` (a tiny generic
FastMCP stdio server shared by examples) through openJiuwen's portable MCP
declaration, then asks the model to add two numbers with the MCP tool.

Requires OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY, OPENJIUWEN_API_BASE and the
optional openjiuwen extra. Run from the repository root:

    python examples/openjiuwen/mcp_tools.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import (
    openjiuwen_config,
    prepare_openjiuwen_logging,
    stream_and_print,
)

from harnessdeck import Runtime


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()

    prepare_openjiuwen_logging()
    server_script = Path(__file__).resolve().parent.parent / "servers" / "mcp_add_server.py"
    mcp_server = {
        "name": "example-add",
        "transport": "stdio",
        "command": [sys.executable, str(server_script)],
        "cwd": str(server_script.parent),
        "timeout_s": 30,
    }
    config = openjiuwen_config(
        mcp_servers=[mcp_server],
        max_iterations=5,
        system_prompt=(
            "Use the MCP add tool for arithmetic and answer briefly. "
            "You MUST call the MCP tool instead of computing the sum yourself."
        ),
    )
    runtime = Runtime()
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-mcp-tools",
        workspace=".",
        instructions="Use the MCP add tool for arithmetic and reply with just the number.",
        config=config,
    ) as session:
        await stream_and_print(
            session,
            "Use the example-add MCP tool to compute 16 + 26. Reply with just the number.",
        )


if __name__ == "__main__":
    asyncio.run(main())
