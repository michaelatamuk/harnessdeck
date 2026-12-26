"""Delete saved Claude session files and optional external session-store copies."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any


async def delete_saved_session(
    sdk: dict[str, Any],
    session_id: str,
    cwd: str,
    session_store: Any | None = None,
) -> None:
    """Delete one Claude session transcript and its store entry when configured."""

    with suppress(FileNotFoundError):
        await asyncio.to_thread(sdk["delete_session"], session_id, directory=cwd)
    if session_store is not None:
        deleter = sdk.get("delete_session_via_store")
        if callable(deleter):
            await deleter(session_store, session_id, directory=cwd)


__all__ = ["delete_saved_session"]
