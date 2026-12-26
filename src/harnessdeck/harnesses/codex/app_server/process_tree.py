"""Process-tree termination helpers for the Codex app-server subprocess."""

from __future__ import annotations

import asyncio
import os
import signal
from contextlib import suppress


async def kill_process_tree(process: asyncio.subprocess.Process, *, force: bool) -> None:
    """Terminate or force-kill a process and its children on Windows/POSIX."""

    pid = process.pid
    if os.name == "nt":
        if force and pid is not None:
            try:
                killer = await asyncio.create_subprocess_exec(
                    "taskkill",
                    "/F",
                    "/T",
                    "/PID",
                    str(pid),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await asyncio.wait_for(killer.wait(), timeout=5.0)
            except Exception:
                with suppress(Exception):
                    process.kill()
        else:
            with suppress(Exception):
                process.terminate()
    else:
        sig = getattr(signal, "SIGKILL", signal.SIGTERM) if force else signal.SIGTERM
        killpg = getattr(os, "killpg", None)
        getpgid = getattr(os, "getpgid", None)
        if pid is not None and callable(killpg) and callable(getpgid):
            with suppress(Exception):
                killpg(getpgid(pid), sig)
        with suppress(Exception):
            process.kill() if force else process.terminate()
    with suppress(Exception):
        await asyncio.wait_for(process.wait(), timeout=5.0)


__all__ = ["kill_process_tree"]
