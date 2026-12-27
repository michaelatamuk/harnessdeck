"""Submit a task with an inline skill and a portable MCP server declaration.

Mock ignores the MCP server process, so this runs offline. Real harnesses that
support MCP connect the declared server; harnesses with portable skills get the
skill instructions composed into the session prompt.

Run from ``packages/harnessdeck-control``:

    python examples/skills_mcp.py
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from _shared import default_db

from harnessdeck_control import ControlService, TaskRequest


async def run(db_path: Path) -> None:
    service = ControlService(db_path, workers=1)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt="hello with options",
                harness="mock",
                workspace=str(Path.cwd()),
                title="skills + mcp task",
                skills=[
                    {
                        "name": "brief-answers",
                        "description": "Keep answers short.",
                        "instructions": "Answer in one short sentence.",
                    }
                ],
                mcp_servers=[
                    {
                        "name": "local-add",
                        "transport": "stdio",
                        "command": "python",
                        "args": ["-c", "pass"],
                    }
                ],
            )
        )
        done = await service.wait_for_task(task.id, timeout=15)
        print(f"task:   {done.id} ({done.status.value})")
        print(f"result: {done.result_text}")
        print(f"skills: {[skill.name for skill in done.skills]}")
        print(f"mcp:    {[server.name for server in done.mcp_servers]}")
    finally:
        await service.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("skills-mcp")), help="SQLite database path")
    args = parser.parse_args()
    asyncio.run(run(Path(args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
