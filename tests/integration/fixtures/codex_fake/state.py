"""Persistent in-memory/file state for the fake Codex app-server."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

DEFAULT_MODELS: list[dict[str, Any]] = [
    {
        "id": "codex-mini",
        "model": "codex-mini",
        "displayName": "Codex Mini",
        "description": "Deterministic fake mini model.",
        "hidden": False,
        "isDefault": True,
        "defaultReasoningEffort": "medium",
        "supportedReasoningEfforts": [
            {"reasoningEffort": "low", "description": "Low effort"},
            {"reasoningEffort": "medium", "description": "Medium effort"},
            {"reasoningEffort": "high", "description": "High effort"},
        ],
        "inputModalities": ["text", "image"],
        "supportsPersonality": False,
    },
    {
        "id": "codex-max",
        "model": "codex-max",
        "displayName": "Codex Max",
        "description": "Deterministic fake max model.",
        "hidden": False,
        "isDefault": False,
        "defaultReasoningEffort": "high",
        "supportedReasoningEfforts": [
            {"reasoningEffort": "low", "description": "Low effort"},
            {"reasoningEffort": "high", "description": "High effort"},
            {"reasoningEffort": "max", "description": "Max effort"},
        ],
        "inputModalities": ["text", "image"],
        "supportsPersonality": False,
    },
]

_MAX_LOG = 600


class FakeState:
    """Threads, request logs, and cumulative usage persisted across processes."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.threads: dict[str, dict[str, Any]] = {}
        self.requests: list[dict[str, Any]] = []
        self.client_responses: list[dict[str, Any]] = []
        if path is not None and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            if isinstance(data, dict):
                threads = data.get("threads")
                if isinstance(threads, dict):
                    self.threads = {
                        str(key): dict(value)
                        for key, value in threads.items()
                        if isinstance(value, dict)
                    }
                requests = data.get("requests")
                if isinstance(requests, list):
                    self.requests = [item for item in requests if isinstance(item, dict)]
                responses = data.get("client_responses")
                if isinstance(responses, list):
                    self.client_responses = [
                        item for item in responses if isinstance(item, dict)
                    ]

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            # Ephemeral threads are process-local in Codex; never persist them.
            "threads": {
                key: value
                for key, value in self.threads.items()
                if not value.get("ephemeral", False)
            },
            "requests": self.requests[-_MAX_LOG:],
            "client_responses": self.client_responses[-_MAX_LOG:],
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


def models_from_env() -> list[dict[str, Any]]:
    raw = os.environ.get("HARNESSDECK_FAKE_CODEX_MODELS", "").strip()
    if not raw:
        return [dict(item) for item in DEFAULT_MODELS]
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return [dict(item) for item in DEFAULT_MODELS]
    if not isinstance(parsed, list):
        return [dict(item) for item in DEFAULT_MODELS]
    return [dict(item) for item in parsed if isinstance(item, dict)]


__all__ = ["DEFAULT_MODELS", "FakeState", "models_from_env"]
