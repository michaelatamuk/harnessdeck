"""SQLite persistence for Control tasks, approvals, checkpoints, and events."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..domain import (
    ApprovalRecord,
    ApprovalStatus,
    EventRecord,
    Task,
    TaskStatus,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    harness TEXT NOT NULL,
    workspace TEXT NOT NULL,
    instructions TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    result_text TEXT,
    error_code TEXT,
    error_message TEXT,
    native_session_id TEXT,
    checkpoint_json TEXT,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    cost_micros INTEGER NOT NULL DEFAULT 0,
    currency TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments_json TEXT NOT NULL,
    reason TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolution_reason TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    type TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_approvals_task ON approvals(task_id);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id, id);
"""


def _decode_json_object(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _task_from_row(row: sqlite3.Row) -> Task:
    return Task(
        id=str(row["id"]),
        title=str(row["title"]),
        prompt=str(row["prompt"]),
        harness=str(row["harness"]),
        workspace=str(row["workspace"]),
        instructions=str(row["instructions"]),
        status=TaskStatus(str(row["status"])),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        result_text=row["result_text"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        native_session_id=row["native_session_id"],
        checkpoint_saved=row["checkpoint_json"] is not None,
        total_tokens=int(row["total_tokens"]),
        cost_micros=int(row["cost_micros"]),
        currency=row["currency"],
        duration_ms=int(row["duration_ms"]),
    )


def _approval_from_row(row: sqlite3.Row) -> ApprovalRecord:
    return ApprovalRecord(
        id=str(row["id"]),
        task_id=str(row["task_id"]),
        request_id=str(row["request_id"]),
        tool_name=str(row["tool_name"]),
        arguments=_decode_json_object(str(row["arguments_json"])),
        reason=row["reason"],
        status=ApprovalStatus(str(row["status"])),
        created_at=str(row["created_at"]),
        resolved_at=row["resolved_at"],
        resolution_reason=row["resolution_reason"],
    )


def _event_from_row(row: sqlite3.Row) -> EventRecord:
    return EventRecord(
        id=int(row["id"]),
        task_id=str(row["task_id"]),
        type=str(row["type"]),
        message=str(row["message"]),
        data=_decode_json_object(str(row["data_json"])),
        created_at=str(row["created_at"]),
    )


def _migrate_task_columns(connection: sqlite3.Connection) -> None:
    existing = {str(row["name"]) for row in connection.execute("PRAGMA table_info(tasks)")}
    additions = {
        "cost_micros": "INTEGER NOT NULL DEFAULT 0",
        "currency": "TEXT",
    }
    for name, ddl in additions.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE tasks ADD COLUMN {name} {ddl}")


class SQLiteStore:
    """Durable Control storage backed by one SQLite database file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.executescript(_SCHEMA)
            _migrate_task_columns(connection)
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")
        return connection

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------

    def create_task(self, task: Task) -> Task:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO tasks (
                    id, title, prompt, harness, workspace, instructions, status,
                    created_at, updated_at, result_text, error_code, error_message,
                    native_session_id, checkpoint_json, total_tokens, cost_micros,
                    currency, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)
                """,
                (
                    task.id,
                    task.title,
                    task.prompt,
                    task.harness,
                    task.workspace,
                    task.instructions,
                    task.status.value,
                    task.created_at,
                    task.updated_at,
                    task.result_text,
                    task.error_code,
                    task.error_message,
                    task.native_session_id,
                    task.total_tokens,
                    task.cost_micros,
                    task.currency,
                    task.duration_ms,
                ),
            )
            connection.commit()
        return task

    def get_task(self, task_id: str) -> Task | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _task_from_row(row) if row is not None else None

    def list_tasks(self, limit: int = 200) -> list[Task]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_task_from_row(row) for row in rows]

    def next_queued_task(self) -> Task | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY updated_at ASC, id ASC LIMIT 1",
                (TaskStatus.QUEUED.value,),
            ).fetchone()
        return _task_from_row(row) if row is not None else None

    def claim_next_queued(self, now: str) -> Task | None:
        """Atomically move the oldest queued task to RUNNING for one worker."""

        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY updated_at ASC, id ASC LIMIT 1",
                (TaskStatus.QUEUED.value,),
            ).fetchone()
            if row is None:
                connection.rollback()
                return None
            task_id = str(row["id"])
            cursor = connection.execute(
                """
                UPDATE tasks
                SET status = ?, updated_at = ?, error_code = NULL, error_message = NULL
                WHERE id = ? AND status = ?
                """,
                (TaskStatus.RUNNING.value, now, task_id, TaskStatus.QUEUED.value),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                return None
            connection.commit()
        return replace(
            _task_from_row(row),
            status=TaskStatus.RUNNING,
            updated_at=now,
            error_code=None,
            error_message=None,
        )

    def update_task(self, task: Task) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                UPDATE tasks SET
                    title = ?, prompt = ?, harness = ?, workspace = ?, instructions = ?,
                    status = ?, created_at = ?, updated_at = ?, result_text = ?,
                    error_code = ?, error_message = ?, native_session_id = ?,
                    total_tokens = ?, cost_micros = ?, currency = ?, duration_ms = ?
                WHERE id = ?
                """,
                (
                    task.title,
                    task.prompt,
                    task.harness,
                    task.workspace,
                    task.instructions,
                    task.status.value,
                    task.created_at,
                    task.updated_at,
                    task.result_text,
                    task.error_code,
                    task.error_message,
                    task.native_session_id,
                    task.total_tokens,
                    task.cost_micros,
                    task.currency,
                    task.duration_ms,
                    task.id,
                ),
            )
            connection.commit()

    def save_checkpoint(
        self, task_id: str, checkpoint_json: str | None, native_session_id: str | None
    ) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                "UPDATE tasks SET checkpoint_json = ?, native_session_id = ? WHERE id = ?",
                (checkpoint_json, native_session_id, task_id),
            )
            connection.commit()

    def get_checkpoint_json(self, task_id: str) -> str | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT checkpoint_json FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        if row is None or row["checkpoint_json"] is None:
            return None
        return str(row["checkpoint_json"])

    def recover_interrupted(self, now: str) -> tuple[int, int]:
        """Fail interrupted tasks and expire pending approvals after a restart."""

        with closing(self._connect()) as connection:
            expired = connection.execute(
                """
                UPDATE approvals
                SET status = ?, resolved_at = ?, resolution_reason = ?
                WHERE status = ?
                """,
                (
                    ApprovalStatus.EXPIRED.value,
                    now,
                    "Control restarted while the approval was pending",
                    ApprovalStatus.PENDING.value,
                ),
            ).rowcount
            failed = connection.execute(
                """
                UPDATE tasks
                SET status = ?, error_code = ?, error_message = ?, updated_at = ?
                WHERE status IN (?, ?)
                """,
                (
                    TaskStatus.FAILED.value,
                    "control_interrupted",
                    "Task was interrupted when Control stopped; resume from checkpoint if saved",
                    now,
                    TaskStatus.RUNNING.value,
                    TaskStatus.WAITING_APPROVAL.value,
                ),
            ).rowcount
            connection.commit()
        return int(failed), int(expired)

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------

    def create_approval(self, approval: ApprovalRecord) -> ApprovalRecord:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO approvals (
                    id, task_id, request_id, tool_name, arguments_json, reason,
                    status, created_at, resolved_at, resolution_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval.id,
                    approval.task_id,
                    approval.request_id,
                    approval.tool_name,
                    json.dumps(dict(approval.arguments), sort_keys=True),
                    approval.reason,
                    approval.status.value,
                    approval.created_at,
                    approval.resolved_at,
                    approval.resolution_reason,
                ),
            )
            connection.commit()
        return approval

    def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM approvals WHERE id = ?", (approval_id,)
            ).fetchone()
        return _approval_from_row(row) if row is not None else None

    def list_approvals(
        self,
        *,
        status: ApprovalStatus | None = None,
        task_id: str | None = None,
    ) -> list[ApprovalRecord]:
        clauses: list[str] = []
        values: list[Any] = []
        if status is not None:
            clauses.append("status = ?")
            values.append(status.value)
        if task_id is not None:
            clauses.append("task_id = ?")
            values.append(task_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT * FROM approvals{where} ORDER BY created_at ASC, id ASC", values
            ).fetchall()
        return [_approval_from_row(row) for row in rows]

    def resolve_approval(
        self,
        approval_id: str,
        *,
        status: ApprovalStatus,
        resolved_at: str,
        resolution_reason: str | None,
    ) -> ApprovalRecord | None:
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                """
                UPDATE approvals
                SET status = ?, resolved_at = ?, resolution_reason = ?
                WHERE id = ? AND status = ?
                """,
                (
                    status.value,
                    resolved_at,
                    resolution_reason,
                    approval_id,
                    ApprovalStatus.PENDING.value,
                ),
            )
            connection.commit()
            if cursor.rowcount == 0:
                return None
        return self.get_approval(approval_id)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def add_event(
        self,
        task_id: str,
        event_type: str,
        message: str,
        data: Mapping[str, Any],
        created_at: str,
    ) -> EventRecord:
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                """
                INSERT INTO events (task_id, type, message, data_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    event_type,
                    message,
                    json.dumps(dict(data), sort_keys=True, default=str),
                    created_at,
                ),
            )
            connection.commit()
            event_id = int(cursor.lastrowid or 0)
        return EventRecord(
            id=event_id,
            task_id=task_id,
            type=event_type,
            message=message,
            data=dict(data),
            created_at=created_at,
        )

    def list_events(
        self,
        *,
        task_id: str | None = None,
        after_id: int = 0,
        limit: int = 500,
    ) -> list[EventRecord]:
        clauses = ["id > ?"]
        values: list[Any] = [after_id]
        if task_id is not None:
            clauses.append("task_id = ?")
            values.append(task_id)
        values.append(limit)
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT * FROM events WHERE {' AND '.join(clauses)} ORDER BY id ASC LIMIT ?",
                values,
            ).fetchall()
        return [_event_from_row(row) for row in rows]


__all__ = ["SQLiteStore"]
