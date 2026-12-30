"""Stable fingerprints for idempotency, approvals, and checkpoint validation."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from .task_options import mcp_servers_to_dicts, skills_to_dicts
from .tasks import Task, TaskRequest


def _digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def request_fingerprint(request: TaskRequest, workspace: str) -> str:
    """Fingerprint a task submission so an idempotency key cannot change payload."""

    return _digest(
        {
            "prompt": request.prompt,
            "harness": request.harness,
            "workspace": workspace,
            "instructions": request.instructions,
            "title": request.title,
            "priority": request.priority,
            "max_attempts": request.max_attempts,
            "skills": skills_to_dicts(request.skills),
            "mcp_servers": mcp_servers_to_dicts(request.mcp_servers),
        }
    )


def task_config_fingerprint(task: Task) -> str:
    """Fingerprint the execution configuration a checkpoint belongs to."""

    return _digest(
        {
            "harness": task.harness,
            "workspace": task.workspace,
            "instructions": task.instructions,
            "skills": skills_to_dicts(task.skills),
            "mcp_servers": mcp_servers_to_dicts(task.mcp_servers),
        }
    )


def action_fingerprint(
    task: Task,
    tool_name: str,
    arguments: Mapping[str, Any],
    reason: str | None = None,
) -> str:
    """Bind an approval to the exact attempt, task config, tool, and arguments."""

    return _digest(
        {
            "task_config": task_config_fingerprint(task),
            "task_id": task.id,
            "attempt": task.attempt,
            "prompt": task.prompt,
            "tool_name": tool_name,
            "arguments": dict(arguments),
            "reason": reason,
        }
    )


__all__ = ["action_fingerprint", "request_fingerprint", "task_config_fingerprint"]
