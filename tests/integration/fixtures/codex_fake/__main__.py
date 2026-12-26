"""Run the fake Codex app-server over stdio."""

from __future__ import annotations

import asyncio

from .server import FakeCodexServer


async def _main() -> None:
    await FakeCodexServer().run()


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    main()
