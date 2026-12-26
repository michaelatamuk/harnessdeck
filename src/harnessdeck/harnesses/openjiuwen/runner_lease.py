"""Reference-counted lease for the process-global openJiuwen Runner."""

from __future__ import annotations

import asyncio

from .sdk import load_openjiuwen_sdk


class OpenJiuwenRunnerLease:
    """Reference-counted, event-loop-aware lease for openJiuwen's global Runner.

    ``Runner.start`` and ``Runner.stop`` manage process-global state. Several
    HarnessDeck harnesses may be open at once, so the Runner is started before
    the first harness and stopped after the last one closes on that event loop.
    """

    _loop: asyncio.AbstractEventLoop | None = None
    _lock: asyncio.Lock | None = None
    _count = 0

    @classmethod
    def _for_current_loop(cls) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if cls._loop is not loop:
            # A new event loop means the old Runner state cannot be reused. The
            # previous loop's tests/harnesses are gone, so start a fresh count.
            cls._loop = loop
            cls._lock = asyncio.Lock()
            cls._count = 0
        assert cls._lock is not None
        return cls._lock

    @classmethod
    async def acquire(cls) -> None:
        lock = cls._for_current_loop()
        async with lock:
            if cls._count == 0:
                sdk = load_openjiuwen_sdk()
                await sdk["Runner"].start()
            cls._count += 1

    @classmethod
    async def release(cls) -> None:
        if cls._loop is not asyncio.get_running_loop() or cls._lock is None:
            return
        async with cls._lock:
            if cls._count == 0:
                return
            cls._count -= 1
            if cls._count == 0:
                sdk = load_openjiuwen_sdk()
                await sdk["Runner"].stop()
