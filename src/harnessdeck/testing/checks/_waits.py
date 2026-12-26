"""Small async waiting helper shared by conformance checks."""

from __future__ import annotations

import asyncio


async def wait_for_event(event: asyncio.Event, *, timeout: float = 20.0, label: str = "event") -> None:
    """Wait for ``event`` or raise a conformance AssertionError."""

    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
    except TimeoutError:
        raise AssertionError(f"timed out waiting for {label}") from None


__all__ = ["wait_for_event"]
