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
    DeliveryRecord,
    DeliveryStatus,
    EventRecord,
    Schedule,
    Task,
    TaskStatus,
    Webhook,
    mcp_servers_from_json,
    mcp_servers_to_json,
    skills_from_json,
    skills_to_json,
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
    checkpoint_fingerprint TEXT,
    priority INTEGER NOT NULL DEFAULT 0,
    attempt INTEGER NOT NULL DEFAULT 1,
    max_attempts INTEGER NOT NULL DEFAULT 1,
    skills_json TEXT NOT NULL DEFAULT '[]',
    mcp_servers_json TEXT NOT NULL DEFAULT '[]',
    total_tokens INTEGER NOT NULL DEFAULT 0,
    cost_micros INTEGER NOT NULL DEFAULT 0,
    currency TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    owner TEXT NOT NULL DEFAULT 'local'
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
    resolution_reason TEXT,
    attempt INTEGER NOT NULL DEFAULT 1,
    action_fingerprint TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    receipt TEXT,
    failure_reason TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    type TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    prompt TEXT NOT NULL,
    harness TEXT NOT NULL,
    workspace TEXT NOT NULL,
    instructions TEXT NOT NULL,
    interval_seconds REAL NOT NULL,
    enabled INTEGER NOT NULL,
    next_run_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_run_at TEXT,
    last_task_id TEXT,
    owner TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS webhooks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    prompt TEXT NOT NULL,
    harness TEXT NOT NULL,
    workspace TEXT NOT NULL,
    instructions TEXT NOT NULL,
    enabled INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_triggered_at TEXT,
    last_task_id TEXT,
    owner TEXT NOT NULL DEFAULT 'local'
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_approvals_task ON approvals(task_id);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id, id);
CREATE INDEX IF NOT EXISTS idx_schedules_due ON schedules(enabled, next_run_at);
CREATE INDEX IF NOT EXISTS idx_idempotency_task ON idempotency_keys(task_id);
CREATE INDEX IF NOT EXISTS idx_deliveries_task ON deliveries(task_id, created_at);
CREATE INDEX IF NOT EXISTS idx_deliveries_status ON deliveries(status);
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
        priority=int(row["priority"]),
        attempt=int(row["attempt"]),
        max_attempts=int(row["max_attempts"]),
        skills=skills_from_json(str(row["skills_json"])),
        mcp_servers=mcp_servers_from_json(str(row["mcp_servers_json"])),
        total_tokens=int(row["total_tokens"]),
        cost_micros=int(row["cost_micros"]),
        currency=row["currency"],
        duration_ms=int(row["duration_ms"]),
        checkpoint_fingerprint=row["checkpoint_fingerprint"],
        owner=str(row["owner"]),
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
        attempt=int(row["attempt"]),
        action_fingerprint=str(row["action_fingerprint"]),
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


def _schedule_from_row(row: sqlite3.Row) -> Schedule:
    return Schedule(
        id=str(row["id"]),
        name=str(row["name"]),
        prompt=str(row["prompt"]),
        harness=str(row["harness"]),
        workspace=str(row["workspace"]),
        instructions=str(row["instructions"]),
        interval_seconds=float(row["interval_seconds"]),
        enabled=bool(row["enabled"]),
        next_run_at=str(row["next_run_at"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        last_run_at=row["last_run_at"],
        last_task_id=row["last_task_id"],
        owner=str(row["owner"]),
    )


def _delivery_from_row(row: sqlite3.Row) -> DeliveryRecord:
    return DeliveryRecord(
        id=str(row["id"]),
        task_id=str(row["task_id"]),
        kind=str(row["kind"]),
        status=DeliveryStatus(str(row["status"])),
        attempt=int(row["attempt"]),
        payload=_decode_json_object(str(row["payload_json"])),
        created_at=str(row["created_at"]),
        delivered_at=row["delivered_at"],
        receipt=row["receipt"],
        failure_reason=row["failure_reason"],
    )


def _webhook_from_row(row: sqlite3.Row) -> Webhook:
    return Webhook(
        id=str(row["id"]),
        name=str(row["name"]),
        prompt=str(row["prompt"]),
        harness=str(row["harness"]),
        workspace=str(row["workspace"]),
        instructions=str(row["instructions"]),
        enabled=bool(row["enabled"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        last_triggered_at=row["last_triggered_at"],
        last_task_id=row["last_task_id"],
        owner=str(row["owner"]),
    )


def _migrate_task_columns(connection: sqlite3.Connection) -> None:
    existing = {str(row["name"]) for row in connection.execute("PRAGMA table_info(tasks)")}
    additions = {
        "priority": "INTEGER NOT NULL DEFAULT 0",
        "attempt": "INTEGER NOT NULL DEFAULT 1",
        "max_attempts": "INTEGER NOT NULL DEFAULT 1",
        "skills_json": "TEXT NOT NULL DEFAULT '[]'",
        "mcp_servers_json": "TEXT NOT NULL DEFAULT '[]'",
        "cost_micros": "INTEGER NOT NULL DEFAULT 0",
        "currency": "TEXT",
        "checkpoint_fingerprint": "TEXT",
        "owner": "TEXT NOT NULL DEFAULT 'local'",
    }
    for name, ddl in additions.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE tasks ADD COLUMN {name} {ddl}")


def _migrate_automation_columns(connection: sqlite3.Connection) -> None:
    for table in ("schedules", "webhooks"):
        existing = {str(row["name"]) for row in connection.execute(f"PRAGMA table_info({table})")}
        if "owner" not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT NOT NULL DEFAULT 'local'")


def _migrate_approval_columns(connection: sqlite3.Connection) -> None:
    existing = {str(row["name"]) for row in connection.execute("PRAGMA table_info(approvals)")}
    additions = {
        "attempt": "INTEGER NOT NULL DEFAULT 1",
        "action_fingerprint": "TEXT NOT NULL DEFAULT ''",
    }
    for name, ddl in additions.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE approvals ADD COLUMN {name} {ddl}")


def _insert_task(connection: sqlite3.Connection, task: Task) -> None:
    connection.execute(
        """
        INSERT INTO tasks (
            id, title, prompt, harness, workspace, instructions, status,
            created_at, updated_at, result_text, error_code, error_message,
            native_session_id, checkpoint_json, priority, attempt, max_attempts,
            skills_json, mcp_servers_json, total_tokens, cost_micros, currency,
            duration_ms, owner
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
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
            task.priority,
            task.attempt,
            task.max_attempts,
            skills_to_json(task.skills),
            mcp_servers_to_json(task.mcp_servers),
            task.total_tokens,
            task.cost_micros,
            task.currency,
            task.duration_ms,
            task.owner,
        ),
    )


class SQLiteStore:
    """Durable Control storage backed by one SQLite database file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.executescript(_SCHEMA)
            _migrate_task_columns(connection)
            _migrate_approval_columns(connection)
            _migrate_automation_columns(connection)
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
            _insert_task(connection, task)
            connection.commit()
        return task

    def create_task_idempotent(
        self,
        task: Task,
        *,
        idempotency_key: str,
        request_fingerprint: str,
    ) -> tuple[str, bool, str]:
        """Insert a task and key atomically; return (task_id, created, fingerprint)."""

        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT task_id, request_fingerprint FROM idempotency_keys WHERE key = ?",
                (idempotency_key,),
            ).fetchone()
            if row is not None:
                connection.rollback()
                return str(row["task_id"]), False, str(row["request_fingerprint"])
            _insert_task(connection, task)
            connection.execute(
                """
                INSERT INTO idempotency_keys (key, task_id, request_fingerprint, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (idempotency_key, task.id, request_fingerprint, task.created_at),
            )
            connection.commit()
        return task.id, True, request_fingerprint

    def get_task(self, task_id: str) -> Task | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _task_from_row(row) if row is not None else None

    def list_tasks(self, limit: int = 200, *, owner: str | None = None) -> list[Task]:
        with closing(self._connect()) as connection:
            if owner is None:
                rows = connection.execute(
                    "SELECT * FROM tasks ORDER BY created_at DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM tasks WHERE owner = ?
                    ORDER BY created_at DESC, id DESC LIMIT ?
                    """,
                    (owner, limit),
                ).fetchall()
        return [_task_from_row(row) for row in rows]

    def next_queued_task(self) -> Task | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT * FROM tasks WHERE status = ?
                ORDER BY priority DESC, updated_at ASC, id ASC LIMIT 1
                """,
                (TaskStatus.QUEUED.value,),
            ).fetchone()
        return _task_from_row(row) if row is not None else None

    def claim_next_queued(self, now: str) -> Task | None:
        """Atomically move the oldest queued task to RUNNING for one worker."""

        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT * FROM tasks WHERE status = ?
                ORDER BY priority DESC, updated_at ASC, id ASC LIMIT 1
                """,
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
                    priority = ?, attempt = ?, max_attempts = ?, skills_json = ?,
                    mcp_servers_json = ?, total_tokens = ?, cost_micros = ?, currency = ?,
                    duration_ms = ?, owner = ?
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
                    task.priority,
                    task.attempt,
                    task.max_attempts,
                    skills_to_json(task.skills),
                    mcp_servers_to_json(task.mcp_servers),
                    task.total_tokens,
                    task.cost_micros,
                    task.currency,
                    task.duration_ms,
                    task.owner,
                    task.id,
                ),
            )
            connection.commit()

    def save_checkpoint(
        self,
        task_id: str,
        checkpoint_json: str | None,
        native_session_id: str | None,
        checkpoint_fingerprint: str | None = None,
    ) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                UPDATE tasks
                SET checkpoint_json = ?, native_session_id = ?, checkpoint_fingerprint = ?
                WHERE id = ?
                """,
                (checkpoint_json, native_session_id, checkpoint_fingerprint, task_id),
            )
            connection.commit()

    def get_checkpoint_record(self, task_id: str) -> tuple[str | None, str | None]:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT checkpoint_json, checkpoint_fingerprint FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
        if row is None or row["checkpoint_json"] is None:
            return None, None
        fingerprint = row["checkpoint_fingerprint"]
        return str(row["checkpoint_json"]), str(fingerprint) if fingerprint is not None else None

    def get_checkpoint_json(self, task_id: str) -> str | None:
        checkpoint_json, _ = self.get_checkpoint_record(task_id)
        return checkpoint_json

    def recover_interrupted(self, now: str) -> tuple[int, int]:
        """Fail interrupted tasks and expire pending approvals after a restart.

        If a task was interrupted while a tool call was in flight, record
        ``tool_outcome_unknown`` and emit an audit event instead of allowing a
        silent retry of a possible side effect.
        """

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
            active_rows = connection.execute(
                "SELECT * FROM tasks WHERE status IN (?, ?)",
                (TaskStatus.RUNNING.value, TaskStatus.WAITING_APPROVAL.value),
            ).fetchall()
            failed = 0
            for row in active_rows:
                task = _task_from_row(row)
                open_calls: dict[str, str] = {}
                tool_rows = connection.execute(
                    """
                    SELECT type, data_json FROM events
                    WHERE task_id = ? AND type IN ('tool.started', 'tool.completed', 'tool.failed')
                    ORDER BY id ASC
                    """,
                    (task.id,),
                ).fetchall()
                for tool_row in tool_rows:
                    data = _decode_json_object(str(tool_row["data_json"]))
                    event_attempt = data.get("attempt")
                    if isinstance(event_attempt, int) and event_attempt != task.attempt:
                        continue
                    call_id = data.get("tool_call_id")
                    if not isinstance(call_id, str) or not call_id:
                        continue
                    if str(tool_row["type"]) == "tool.started":
                        open_calls[call_id] = str(data.get("name") or "tool")
                    else:
                        open_calls.pop(call_id, None)
                if open_calls:
                    names = sorted(set(open_calls.values()))
                    error_code = "tool_outcome_unknown"
                    error_message = (
                        "Task was interrupted with tool calls in flight ("
                        f"{', '.join(names)}); verify their outcome before retrying"
                    )
                    connection.execute(
                        """
                        INSERT INTO events (task_id, type, message, data_json, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            task.id,
                            "tool.outcome_unknown",
                            f"Tool outcome unknown: {', '.join(names)}",
                            json.dumps(
                                {
                                    "attempt": task.attempt,
                                    "tools": names,
                                    "tool_call_ids": sorted(open_calls),
                                },
                                sort_keys=True,
                                default=str,
                            ),
                            now,
                        ),
                    )
                else:
                    error_code = "control_interrupted"
                    error_message = (
                        "Task was interrupted when Control stopped; "
                        "resume from checkpoint if saved"
                    )
                cursor = connection.execute(
                    """
                    UPDATE tasks
                    SET status = ?, error_code = ?, error_message = ?, updated_at = ?
                    WHERE id = ? AND status IN (?, ?)
                    """,
                    (
                        TaskStatus.FAILED.value,
                        error_code,
                        error_message,
                        now,
                        task.id,
                        TaskStatus.RUNNING.value,
                        TaskStatus.WAITING_APPROVAL.value,
                    ),
                )
                failed += cursor.rowcount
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
                    status, created_at, resolved_at, resolution_reason, attempt,
                    action_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    approval.attempt,
                    approval.action_fingerprint,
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
        owner: str | None = None,
    ) -> list[ApprovalRecord]:
        clauses: list[str] = []
        values: list[Any] = []
        join = ""
        if owner is not None:
            join = " JOIN tasks t ON t.id = a.task_id"
            clauses.append("t.owner = ?")
            values.append(owner)
        if status is not None:
            clauses.append("a.status = ?")
            values.append(status.value)
        if task_id is not None:
            clauses.append("a.task_id = ?")
            values.append(task_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT a.* FROM approvals a{join}{where} ORDER BY a.created_at ASC, a.id ASC",
                values,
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
        owner: str | None = None,
    ) -> list[EventRecord]:
        clauses = ["e.id > ?"]
        values: list[Any] = [after_id]
        join = ""
        if owner is not None:
            join = " JOIN tasks t ON t.id = e.task_id"
            clauses.append("t.owner = ?")
            values.append(owner)
        if task_id is not None:
            clauses.append("e.task_id = ?")
            values.append(task_id)
        values.append(limit)
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT e.* FROM events e{join} WHERE {' AND '.join(clauses)} "
                "ORDER BY e.id ASC LIMIT ?",
                values,
            ).fetchall()
        return [_event_from_row(row) for row in rows]

    # ------------------------------------------------------------------
    # Schedules
    # ------------------------------------------------------------------

    def create_schedule(self, schedule: Schedule) -> Schedule:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO schedules (
                    id, name, prompt, harness, workspace, instructions, interval_seconds,
                    enabled, next_run_at, created_at, updated_at, last_run_at, last_task_id,
                    owner
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    schedule.id,
                    schedule.name,
                    schedule.prompt,
                    schedule.harness,
                    schedule.workspace,
                    schedule.instructions,
                    schedule.interval_seconds,
                    int(schedule.enabled),
                    schedule.next_run_at,
                    schedule.created_at,
                    schedule.updated_at,
                    schedule.last_run_at,
                    schedule.last_task_id,
                    schedule.owner,
                ),
            )
            connection.commit()
        return schedule

    def get_schedule(self, schedule_id: str) -> Schedule | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM schedules WHERE id = ?", (schedule_id,)
            ).fetchone()
        return _schedule_from_row(row) if row is not None else None

    def list_schedules(
        self, *, enabled: bool | None = None, owner: str | None = None
    ) -> list[Schedule]:
        clauses: list[str] = []
        values: list[Any] = []
        if enabled is not None:
            clauses.append("enabled = ?")
            values.append(int(enabled))
        if owner is not None:
            clauses.append("owner = ?")
            values.append(owner)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT * FROM schedules{where} ORDER BY created_at DESC, id DESC", values
            ).fetchall()
        return [_schedule_from_row(row) for row in rows]

    def due_schedules(self, now: str) -> list[Schedule]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT * FROM schedules
                WHERE enabled = 1 AND next_run_at <= ?
                ORDER BY next_run_at ASC, id ASC
                """,
                (now,),
            ).fetchall()
        return [_schedule_from_row(row) for row in rows]

    def update_schedule(self, schedule: Schedule) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                UPDATE schedules SET
                    name = ?, prompt = ?, harness = ?, workspace = ?, instructions = ?,
                    interval_seconds = ?, enabled = ?, next_run_at = ?, created_at = ?,
                    updated_at = ?, last_run_at = ?, last_task_id = ?
                WHERE id = ?
                """,
                (
                    schedule.name,
                    schedule.prompt,
                    schedule.harness,
                    schedule.workspace,
                    schedule.instructions,
                    schedule.interval_seconds,
                    int(schedule.enabled),
                    schedule.next_run_at,
                    schedule.created_at,
                    schedule.updated_at,
                    schedule.last_run_at,
                    schedule.last_task_id,
                    schedule.id,
                ),
            )
            connection.commit()

    def delete_schedule(self, schedule_id: str) -> bool:
        with closing(self._connect()) as connection:
            cursor = connection.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
            connection.commit()
        return cursor.rowcount == 1

    # ------------------------------------------------------------------
    # Webhooks
    # ------------------------------------------------------------------

    def create_webhook(self, webhook: Webhook) -> Webhook:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO webhooks (
                    id, name, prompt, harness, workspace, instructions, enabled,
                    created_at, updated_at, last_triggered_at, last_task_id, owner
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    webhook.id,
                    webhook.name,
                    webhook.prompt,
                    webhook.harness,
                    webhook.workspace,
                    webhook.instructions,
                    int(webhook.enabled),
                    webhook.created_at,
                    webhook.updated_at,
                    webhook.last_triggered_at,
                    webhook.last_task_id,
                    webhook.owner,
                ),
            )
            connection.commit()
        return webhook

    def get_webhook(self, webhook_id: str) -> Webhook | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM webhooks WHERE id = ?", (webhook_id,)
            ).fetchone()
        return _webhook_from_row(row) if row is not None else None

    def list_webhooks(self, *, owner: str | None = None) -> list[Webhook]:
        with closing(self._connect()) as connection:
            if owner is None:
                rows = connection.execute(
                    "SELECT * FROM webhooks ORDER BY created_at DESC, id DESC"
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM webhooks WHERE owner = ?
                    ORDER BY created_at DESC, id DESC
                    """,
                    (owner,),
                ).fetchall()
        return [_webhook_from_row(row) for row in rows]

    def update_webhook(self, webhook: Webhook) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                UPDATE webhooks SET
                    name = ?, prompt = ?, harness = ?, workspace = ?, instructions = ?,
                    enabled = ?, created_at = ?, updated_at = ?, last_triggered_at = ?,
                    last_task_id = ?
                WHERE id = ?
                """,
                (
                    webhook.name,
                    webhook.prompt,
                    webhook.harness,
                    webhook.workspace,
                    webhook.instructions,
                    int(webhook.enabled),
                    webhook.created_at,
                    webhook.updated_at,
                    webhook.last_triggered_at,
                    webhook.last_task_id,
                    webhook.id,
                ),
            )
            connection.commit()

    def delete_webhook(self, webhook_id: str) -> bool:
        with closing(self._connect()) as connection:
            cursor = connection.execute("DELETE FROM webhooks WHERE id = ?", (webhook_id,))
            connection.commit()
        return cursor.rowcount == 1

    # ------------------------------------------------------------------
    # Deliveries (result / future artifact outbox)
    # ------------------------------------------------------------------

    def create_delivery(self, delivery: DeliveryRecord) -> DeliveryRecord:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO deliveries (
                    id, task_id, kind, status, attempt, payload_json, created_at,
                    delivered_at, receipt, failure_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    delivery.id,
                    delivery.task_id,
                    delivery.kind,
                    delivery.status.value,
                    delivery.attempt,
                    json.dumps(dict(delivery.payload), sort_keys=True, default=str),
                    delivery.created_at,
                    delivery.delivered_at,
                    delivery.receipt,
                    delivery.failure_reason,
                ),
            )
            connection.commit()
        return delivery

    def get_delivery(self, delivery_id: str) -> DeliveryRecord | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM deliveries WHERE id = ?", (delivery_id,)
            ).fetchone()
        return _delivery_from_row(row) if row is not None else None

    def list_deliveries(
        self,
        *,
        status: DeliveryStatus | None = None,
        task_id: str | None = None,
        owner: str | None = None,
    ) -> list[DeliveryRecord]:
        clauses: list[str] = []
        values: list[Any] = []
        join = ""
        if owner is not None:
            join = " JOIN tasks t ON t.id = d.task_id"
            clauses.append("t.owner = ?")
            values.append(owner)
        if status is not None:
            clauses.append("d.status = ?")
            values.append(status.value)
        if task_id is not None:
            clauses.append("d.task_id = ?")
            values.append(task_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"SELECT d.* FROM deliveries d{join}{where} "
                "ORDER BY d.created_at ASC, d.id ASC",
                values,
            ).fetchall()
        return [_delivery_from_row(row) for row in rows]

    def update_delivery(self, delivery: DeliveryRecord) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                UPDATE deliveries SET
                    status = ?, delivered_at = ?, receipt = ?, failure_reason = ?
                WHERE id = ?
                """,
                (
                    delivery.status.value,
                    delivery.delivered_at,
                    delivery.receipt,
                    delivery.failure_reason,
                    delivery.id,
                ),
            )
            connection.commit()

    # ------------------------------------------------------------------
    # Metrics
    # ------------------------------------------------------------------

    def metrics(self, *, owner: str | None = None) -> dict[str, Any]:
        with closing(self._connect()) as connection:
            task_where = " WHERE owner = ?" if owner is not None else ""
            task_values: tuple[Any, ...] = (owner,) if owner is not None else ()
            task_rows = connection.execute(
                f"""
                SELECT status, COUNT(*) AS count, COALESCE(SUM(total_tokens), 0) AS tokens,
                    COALESCE(SUM(cost_micros), 0) AS cost, COALESCE(SUM(duration_ms), 0) AS duration
                FROM tasks{task_where} GROUP BY status
                """,
                task_values,
            ).fetchall()
            harness_rows = connection.execute(
                f"SELECT harness, COUNT(*) AS count FROM tasks{task_where} GROUP BY harness",
                task_values,
            ).fetchall()
            approval_join = " JOIN tasks t ON t.id = a.task_id" if owner is not None else ""
            approval_where = " WHERE t.owner = ?" if owner is not None else ""
            approval_rows = connection.execute(
                f"SELECT a.status, COUNT(*) AS count FROM approvals a{approval_join}"
                f"{approval_where} GROUP BY a.status",
                task_values,
            ).fetchall()
            delivery_join = " JOIN tasks t ON t.id = d.task_id" if owner is not None else ""
            delivery_where = " WHERE t.owner = ?" if owner is not None else ""
            delivery_rows = connection.execute(
                f"SELECT d.status, COUNT(*) AS count FROM deliveries d{delivery_join}"
                f"{delivery_where} GROUP BY d.status",
                task_values,
            ).fetchall()
        tasks_by_status = {str(row["status"]): int(row["count"]) for row in task_rows}
        return {
            "owner": owner,
            "tasks": {
                "total": sum(tasks_by_status.values()),
                "by_status": tasks_by_status,
                "by_harness": {str(row["harness"]): int(row["count"]) for row in harness_rows},
                "total_tokens": sum(int(row["tokens"]) for row in task_rows),
                "cost_micros": sum(int(row["cost"]) for row in task_rows),
                "duration_ms": sum(int(row["duration"]) for row in task_rows),
            },
            "approvals": {str(row["status"]): int(row["count"]) for row in approval_rows},
            "deliveries": {str(row["status"]): int(row["count"]) for row in delivery_rows},
        }


__all__ = ["SQLiteStore"]
