"""Delete saved Claude session files."""

from __future__ import annotations

import asyncio
from typing import Any


async def delete_saved_session(
    sdk: dict[str, Any], session_id: str, cwd: str
) -> None:
    """Delete one Claude session transcript, tolerating an already missing file."""

    try:
        await asyncio.to_thread(sdk["delete_session"], session_id, directory=cwd)
    except FileNotFoundError:
        return


__all__ = ["delete_saved_session"]
