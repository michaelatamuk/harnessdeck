"""Persistent in-memory/file state for the fake DeepSeek Harness runtime."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

_MAX_LOG = 600
_MAX_SESSION_EVENTS = 2000


class FakeDeepSeekState:
    """Sessions, request logs, and launch metadata persisted across processes."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.sessions: dict[str, dict[str, Any]] = {}
        self.requests: list[dict[str, Any]] = []
        self.client_responses: list[dict[str, Any]] = []
        self.launches: list[dict[str, Any]] = []
        if path is not None and path.exists():
            self._load(path)

    def _load(self, path: Path) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        sessions = data.get("sessions")
        if isinstance(sessions, dict):
            self.sessions = {
                str(key): dict(value)
                for key, value in sessions.items()
                if isinstance(value, dict)
            }
        for field in ("requests", "client_responses", "launches"):
            raw = data.get(field)
            if isinstance(raw, list):
                setattr(
                    self,
                    field,
                    [item for item in raw if isinstance(item, dict)][-_MAX_LOG:],
                )

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        sessions: dict[str, dict[str, Any]] = {}
        for key, session in self.sessions.items():
            copy = dict(session)
            events = copy.get("events")
            if isinstance(events, list):
                copy["events"] = events[-_MAX_SESSION_EVENTS:]
            sessions[key] = copy
        payload = {
            "sessions": sessions,
            "requests": self.requests[-_MAX_LOG:],
            "client_responses": self.client_responses[-_MAX_LOG:],
            "launches": self.launches[-_MAX_LOG:],
        }
        temp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        text = json.dumps(payload, ensure_ascii=False, indent=1)
        for attempt in range(50):
            try:
                temp.write_text(text, encoding="utf-8")
                os.replace(temp, self.path)
                return
            except OSError:
                if attempt == 49:
                    # Never let a transient Windows sharing violation in the
                    # diagnostic state file drop a JSON-RPC response.
                    return
                time.sleep(0.01)

    def log_request(self, method: str, params: Any) -> None:
        self.requests.append({"method": method, "params": params})
        if len(self.requests) > _MAX_LOG:
            self.requests = self.requests[-_MAX_LOG:]

    def log_client_response(
        self, method: str | None, *, result: Any = None, error: Any = None
    ) -> None:
        self.client_responses.append({"method": method, "result": result, "error": error})
        if len(self.client_responses) > _MAX_LOG:
            self.client_responses = self.client_responses[-_MAX_LOG:]

    def log_launch(self, entry: dict[str, Any]) -> None:
        self.launches.append(entry)
        if len(self.launches) > _MAX_LOG:
            self.launches = self.launches[-_MAX_LOG:]


__all__ = ["FakeDeepSeekState"]
