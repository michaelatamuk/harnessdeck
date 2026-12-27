"""Reference-counted process sharing of openJiuwen checkpointers per SQLite store."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, ClassVar

from .store import dispose_checkpointer, ensure_checkpoint_directory


@dataclass(slots=True)
class _PoolEntry:
    checkpointer: Any
    references: int


class OpenJiuwenCheckpointerPool:
    """Share one checkpointer/engine per store path on the current event loop."""

    _loop: asyncio.AbstractEventLoop | None = None
    _lock: asyncio.Lock | None = None
    _entries: ClassVar[dict[str, _PoolEntry]] = {}

    @classmethod
    def _for_current_loop(cls) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if cls._loop is not loop:
            cls._loop = loop
            cls._lock = asyncio.Lock()
            cls._entries = {}
        assert cls._lock is not None
        return cls._lock

    @classmethod
    async def acquire(cls, sdk: dict[str, Any], db_path: str) -> Any:
        """Return the shared checkpointer for ``db_path``, creating it once."""

        lock = cls._for_current_loop()
        async with lock:
            entry = cls._entries.get(db_path)
            if entry is not None:
                entry.references += 1
                return entry.checkpointer
            ensure_checkpoint_directory(db_path)
            checkpointer = await sdk["CheckpointerFactory"].create(
                sdk["CheckpointerConfig"](
                    type="persistence",
                    conf={
                        "db_type": "sqlite",
                        "db_path": db_path,
                        "db_timeout": 30,
                        "db_enable_wal": True,
                    },
                )
            )
            cls._entries[db_path] = _PoolEntry(checkpointer=checkpointer, references=1)
            return checkpointer

    @classmethod
    async def release(cls, db_path: str, checkpointer: Any) -> None:
        """Release one reference and dispose the checkpointer after the last user."""

        if cls._loop is not asyncio.get_running_loop():
            await dispose_checkpointer(checkpointer)
            return
        lock = cls._lock
        if lock is None:
            await dispose_checkpointer(checkpointer)
            return
        async with lock:
            entry = cls._entries.get(db_path)
            if entry is None or entry.checkpointer is not checkpointer:
                await dispose_checkpointer(checkpointer)
                return
            entry.references -= 1
            if entry.references > 0:
                return
            cls._entries.pop(db_path, None)
            await dispose_checkpointer(checkpointer)


__all__ = ["OpenJiuwenCheckpointerPool"]
