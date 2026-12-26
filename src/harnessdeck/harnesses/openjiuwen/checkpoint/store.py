"""SQLite checkpoint store validation and resource disposal for openJiuwen."""

from __future__ import annotations

import os
import sqlite3
from contextlib import suppress
from pathlib import Path
from typing import Any

from ....core.errors.system.checkpoint_error import CheckpointError


def ensure_checkpoint_directory(db_path: str) -> None:
    """Create the checkpoint parent directory with owner-only permissions on POSIX."""

    parent = Path(db_path).parent
    parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        with suppress(OSError):
            os.chmod(parent, 0o700)


def validate_checkpoint_store(db_path: str, *, session_id: str, agent_id: str) -> None:
    """Fail clearly when a required resume checkpoint has no usable SQLite state."""

    path = Path(db_path)
    if not path.is_file():
        raise CheckpointError("openjiuwen checkpoint store does not exist")
    try:
        if path.stat().st_size == 0:
            raise CheckpointError("openjiuwen checkpoint store is empty")
    except OSError:
        raise CheckpointError("openjiuwen checkpoint store is not readable") from None
    try:
        connection = sqlite3.connect(str(path))
    except sqlite3.DatabaseError:
        raise CheckpointError("openjiuwen checkpoint store is unreadable or corrupt") from None
    try:
        table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'kv_store'"
        ).fetchone()
        if table is None:
            raise CheckpointError("openjiuwen checkpoint store has no saved sessions")
        key = f"{session_id}:agent:{agent_id}:agent_state_blobs"
        found = connection.execute(
            "SELECT 1 FROM kv_store WHERE key = ? LIMIT 1", (key,)
        ).fetchone()
        if found is None:
            raise CheckpointError("checkpoint session is not present in the openjiuwen checkpoint store")
    except sqlite3.DatabaseError:
        raise CheckpointError("openjiuwen checkpoint store is unreadable or corrupt") from None
    finally:
        connection.close()


async def dispose_checkpointer(checkpointer: Any) -> None:
    """Best-effort disposal of the checkpointer's SQLAlchemy engine.

    openJiuwen exposes no public close method for persistence checkpointers, so
    the adapter disposes the engine owned by the persistence store when present.
    """

    if checkpointer is None:
        return
    for candidate in (
        getattr(checkpointer, "_kv_store", None),
        getattr(checkpointer, "kv_store", None),
        checkpointer,
    ):
        engine = getattr(candidate, "engine", None)
        dispose = getattr(engine, "dispose", None)
        if callable(dispose):
            with suppress(Exception):
                await dispose()
            return


__all__ = [
    "dispose_checkpointer",
    "ensure_checkpoint_directory",
    "validate_checkpoint_store",
]
