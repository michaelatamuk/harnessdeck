"""Run the fake DeepSeek Harness runtime over stdio."""

from __future__ import annotations

import asyncio

from .server import FakeDeepSeekServer


async def _main() -> None:
    await FakeDeepSeekServer().run()


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    main()
