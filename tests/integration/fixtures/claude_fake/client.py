"""Fake ClaudeSDKClient lifecycle and message dispatch."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

from .script import ClaudeScript


class FakeClaudeClient:
    def __init__(self, state: Any, sdk: dict[str, Any], options: Any = None) -> None:
        self._state = state
        self._sdk = sdk
        self.options = options
        self.session_id: str | None = None
        self.connected = False
        self._prompt = ""
        self._interrupted = asyncio.Event()
        self._current_model = getattr(options, "model", None) or "claude-fake"

    async def connect(self) -> None:
        options = self.options
        self._state.options.append(options)
        resume = getattr(options, "resume", None)
        session_id = getattr(options, "session_id", None)
        fork = bool(getattr(options, "fork_session", False))
        if resume is not None:
            if resume not in self._state.sessions:
                raise self._sdk["CLIConnectionError"](
                    f"No conversation found for session {resume}"
                )
            if fork:
                self.session_id = session_id or str(uuid.uuid4())
                self._state.sessions[self.session_id] = {"parent": resume}
            else:
                self.session_id = resume
        else:
            self.session_id = session_id or str(uuid.uuid4())
            self._state.sessions.setdefault(self.session_id, {})
        if getattr(options, "model", None):
            self._current_model = options.model
        store = getattr(options, "session_store", None)
        if store is not None and hasattr(store, "sessions") and self.session_id:
            store.sessions.setdefault(self.session_id, {})
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False
        self._interrupted.set()

    async def query(self, prompt: str, session_id: str = "default") -> None:
        if not self.connected:
            raise self._sdk["CLIConnectionError"]("Not connected. Call connect() first.")
        _ = session_id
        self._prompt = prompt
        self._state.prompts.append(prompt)
        self._interrupted = asyncio.Event()

    async def interrupt(self) -> None:
        self._state.interrupts += 1
        self._interrupted.set()

    async def set_model(self, model: str | None = None) -> None:
        self._current_model = model or "claude-fake"
        self._state.model_changes.append(self._current_model)
        if self.options is not None:
            self.options.model = self._current_model

    async def get_server_info(self) -> dict[str, Any] | None:
        return self._state.server_info

    def receive_response(self) -> AsyncIterator[Any]:
        async def _iterate() -> AsyncIterator[Any]:
            script = ClaudeScript(self)
            async for message in script.messages():
                yield message

        return _iterate()


__all__ = ["FakeClaudeClient"]
