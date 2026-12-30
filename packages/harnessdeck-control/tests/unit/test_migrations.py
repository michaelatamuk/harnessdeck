"""Migration tests for older Control SQLite databases."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from harnessdeck_control import ApprovalStatus, SQLiteStore, Task, TaskStatus


def test_store_migrates_pre_owner_and_pre_delivery_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE tasks (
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
            priority INTEGER NOT NULL DEFAULT 0,
            attempt INTEGER NOT NULL DEFAULT 1,
            max_attempts INTEGER NOT NULL DEFAULT 1,
            skills_json TEXT NOT NULL DEFAULT '[]',
            mcp_servers_json TEXT NOT NULL DEFAULT '[]',
            total_tokens INTEGER NOT NULL DEFAULT 0,
            cost_micros INTEGER NOT NULL DEFAULT 0,
            currency TEXT,
            duration_ms INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE approvals (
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
        CREATE TABLE schedules (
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
            last_task_id TEXT
        );
        CREATE TABLE webhooks (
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
            last_task_id TEXT
        );
        """
    )
    now = "2026-12-01T00:00:00+00:00"
    connection.execute(
        """
        INSERT INTO tasks (
            id, title, prompt, harness, workspace, instructions, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("legacy-task", "Legacy", "hello", "mock", str(tmp_path), "", "completed", now, now),
    )
    connection.execute(
        """
        INSERT INTO approvals (
            id, task_id, request_id, tool_name, arguments_json, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        ("legacy-approval", "legacy-task", "req", "deploy", "{}", "denied", now),
    )
    connection.execute(
        """
        INSERT INTO schedules (
            id, name, prompt, harness, workspace, instructions, interval_seconds,
            enabled, next_run_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("legacy-schedule", "Legacy schedule", "hello", "mock", str(tmp_path), "", 60, 1, now, now, now),
    )
    connection.execute(
        """
        INSERT INTO webhooks (
            id, name, prompt, harness, workspace, instructions, enabled,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("legacy-webhook", "Legacy hook", "hello", "mock", str(tmp_path), "", 1, now, now),
    )
    connection.commit()
    connection.close()

    store = SQLiteStore(db_path)

    task = store.get_task("legacy-task")
    assert task is not None
    assert task.status is TaskStatus.COMPLETED
    assert task.owner == "local"
    assert task.checkpoint_fingerprint is None
    approval = store.get_approval("legacy-approval")
    assert approval is not None
    assert approval.status is ApprovalStatus.DENIED
    assert approval.attempt == 1
    assert approval.action_fingerprint == ""
    schedule = store.get_schedule("legacy-schedule")
    assert schedule is not None and schedule.owner == "local"
    webhook = store.get_webhook("legacy-webhook")
    assert webhook is not None and webhook.owner == "local"
    assert store.list_deliveries() == []
    assert store.metrics()["tasks"]["total"] == 1

    # Reopening an already-migrated database stays idempotent.
    reopened = SQLiteStore(db_path)
    assert reopened.get_task("legacy-task") == task
    store.create_task(
        Task(
            id="new-task",
            title="New",
            prompt="world",
            harness="mock",
            workspace=str(tmp_path),
            instructions="",
            status=TaskStatus.QUEUED,
            created_at=now,
            updated_at=now,
            owner="alice",
        )
    )
    assert store.get_task("new-task") is not None
