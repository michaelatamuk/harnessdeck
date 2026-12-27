"""Reference-counted lease for the process-global openJiuwen Runner."""

from __future__ import annotations

import asyncio
import atexit
from contextlib import suppress
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from .logging import OpenJiuwenLogging
from .sdk import load_openjiuwen_sdk


class OpenJiuwenRunnerLease:
    """Reference-counted, event-loop-aware lease for openJiuwen's global Runner.

    ``Runner.start`` and ``Runner.stop`` manage process-global state. Several
    HarnessDeck harnesses may be open at once, so the Runner is started before
    the first harness and stopped after the last one closes on that event loop.
    If another library already started the Runner, the lease shares it and
    leaves it running on release.
    """

    _loop: asyncio.AbstractEventLoop | None = None
    _lock: asyncio.Lock | None = None
    _count = 0
    _owned = False
    _logging_snapshot: dict[str, Any] | None = None

    @classmethod
    def _for_current_loop(cls) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if cls._loop is not loop:
            # A new event loop means the old Runner state cannot be reused. The
            # previous loop's tests/harnesses are gone, so start a fresh count.
            cls._loop = loop
            cls._lock = asyncio.Lock()
            cls._count = 0
            cls._owned = False
            cls._logging_snapshot = None
        assert cls._lock is not None
        return cls._lock

    @classmethod
    async def acquire(cls, *, console_logs: bool = False, log_dir: str | None = None) -> None:
        """Start the shared Runner once and route logs for the first harness."""

        lock = cls._for_current_loop()
        async with lock:
            if cls._count == 0:
                snapshot = OpenJiuwenLogging.apply(console_logs=console_logs, log_dir=log_dir)
                try:
                    sdk = load_openjiuwen_sdk()
                    runner = sdk["Runner"]
                    existing = (
                        runner.get_root_task_group()
                        if hasattr(runner, "get_root_task_group")
                        else None
                    )
                    if existing is not None:
                        cls._owned = False
                    else:
                        started = await runner.start()
                        if started is False:
                            raise HarnessTurnError(
                                "openjiuwen Runner reported that it failed to start",
                                code="openjiuwen_runner_start_failed",
                                category="startup",
                            )
                        cls._owned = True
                except HarnessTurnError:
                    OpenJiuwenLogging.restore(snapshot)
                    cls._owned = False
                    raise
                except asyncio.CancelledError:
                    OpenJiuwenLogging.restore(snapshot)
                    cls._owned = False
                    raise
                except Exception as exc:
                    OpenJiuwenLogging.restore(snapshot)
                    cls._owned = False
                    raise HarnessTurnError(
                        f"failed to start openjiuwen Runner: {type(exc).__name__}",
                        code="openjiuwen_runner_start_failed",
                        category="startup",
                    ) from None
                cls._logging_snapshot = snapshot
            cls._count += 1

    @classmethod
    async def release(cls) -> None:
        """Release one lease; stop the Runner only when this lease owns it and is last."""

        if cls._loop is not asyncio.get_running_loop() or cls._lock is None:
            return
        async with cls._lock:
            if cls._count == 0:
                return
            cls._count -= 1
            if cls._count == 0:
                snapshot = cls._logging_snapshot
                cls._logging_snapshot = None
                try:
                    if cls._owned:
                        sdk = load_openjiuwen_sdk()
                        await sdk["Runner"].stop()
                finally:
                    cls._owned = False
                    OpenJiuwenLogging.restore(snapshot)

    @classmethod
    def _best_effort_stop(cls) -> None:
        """Best-effort interpreter-shutdown cleanup for a leaked owned Runner."""

        if cls._count <= 0 or not cls._owned:
            return
        try:
            sdk = load_openjiuwen_sdk()
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(sdk["Runner"].stop())
            finally:
                loop.close()
        except Exception:  # pragma: no cover - interpreter shutdown path
            pass
        finally:
            with suppress(Exception):
                OpenJiuwenLogging.restore(cls._logging_snapshot)
            cls._count = 0
            cls._owned = False
            cls._logging_snapshot = None


atexit.register(OpenJiuwenRunnerLease._best_effort_stop)
