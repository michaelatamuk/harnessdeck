"""Run the fake ACP agent over stdio."""

from __future__ import annotations

import asyncio

from .server import FakeAcpAgent


async def _main() -> None:
    await FakeAcpAgent().run()


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    main()
