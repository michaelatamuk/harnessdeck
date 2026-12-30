"""SQLite-backed host adapter for openJiuwen PersistentAgent."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from uuid import uuid4


class _UnusedPipeline:
    def __init__(self, store: Any) -> None:
        self._store = store
        self._ops: list[tuple[str, str, Any]] = []

    async def set(self, key: str, value: str | bytes, ttl: int | None = None) -> Any:
        _ = ttl
        self._ops.append(("set", key, value))
        return self

    async def get(self, key: str) -> Any:
        self._ops.append(("get", key, None))
        return self

    async def execute(self) -> list[Any]:
        results: list[Any] = []
        for op, key, value in self._ops:
            if op == "set":
                await self._store.set(key, value)
                results.append(None)
            else:
                results.append(await self._store.get(key))
        self._ops.clear()
        return results


def create_persistent_host(
    db_path: str, *, workspace_root: str | None = None, workspace_writable: bool = False
) -> Any:
    """Create a SQLite host implementing PersistentAgent KV, commit, budget, and workspace ports."""

    from openjiuwen.core.foundation.store.base_kv_store import BaseKVStore
    from openjiuwen.harness.persistent_agent.execution.session_state import session_key_prefix
    from openjiuwen.harness.persistent_agent.schema.events import AgentEvent
    from openjiuwen.harness.persistent_agent.schema.port_results import BudgetAdmission, BudgetReport
    from openjiuwen.harness.persistent_agent.schema.protocol import InvocationRef
    from openjiuwen.harness.persistent_agent.workspace.access import (
        WorkspaceReadScope,
        WorkspaceWriteScope,
    )

    class SQLitePersistentHost(BaseKVStore):  # type: ignore[misc]
        def __init__(self, path: str) -> None:
            self.path = Path(path).expanduser().resolve()
            self.workspace_root = (
                Path(workspace_root).expanduser().resolve() if workspace_root is not None else None
            )
            self.workspace_writable = workspace_writable
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._connect()) as connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS pa_kv (
                        key TEXT PRIMARY KEY,
                        value BLOB NOT NULL,
                        is_bytes INTEGER NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS pa_events (
                        event_id TEXT PRIMARY KEY,
                        namespace_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        request_id TEXT NOT NULL,
                        execution_id TEXT NOT NULL,
                        local_seq INTEGER NOT NULL,
                        event_json TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_pa_events_exec
                        ON pa_events(session_id, request_id, execution_id, local_seq);
                    CREATE TABLE IF NOT EXISTS pa_budget (
                        execution_id TEXT NOT NULL,
                        model_call_id TEXT NOT NULL,
                        usage_json TEXT,
                        PRIMARY KEY (execution_id, model_call_id)
                    );
                    """
                )
                connection.commit()

        def _connect(self) -> sqlite3.Connection:
            connection = sqlite3.connect(self.path, timeout=30.0)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA busy_timeout=30000")
            return connection

        # BaseKVStore ---------------------------------------------------
        async def set(self, key: str, value: str | bytes) -> None:
            data = value if isinstance(value, bytes) else value.encode("utf-8")
            is_bytes = 1 if isinstance(value, bytes) else 0
            with closing(self._connect()) as connection:
                connection.execute(
                    """
                    INSERT INTO pa_kv (key, value, is_bytes) VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, is_bytes = excluded.is_bytes
                    """,
                    (key, data, is_bytes),
                )
                connection.commit()

        async def exclusive_set(
            self, key: str, value: str | bytes, expiry: int | None = None
        ) -> bool:
            _ = expiry
            data = value if isinstance(value, bytes) else value.encode("utf-8")
            is_bytes = 1 if isinstance(value, bytes) else 0
            with closing(self._connect()) as connection:
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO pa_kv (key, value, is_bytes) VALUES (?, ?, ?)",
                    (key, data, is_bytes),
                )
                connection.commit()
            return cursor.rowcount == 1

        async def get(self, key: str) -> str | bytes | None:
            with closing(self._connect()) as connection:
                row = connection.execute(
                    "SELECT value, is_bytes FROM pa_kv WHERE key = ?", (key,)
                ).fetchone()
            if row is None:
                return None
            raw = bytes(row["value"])
            return raw if int(row["is_bytes"]) else raw.decode("utf-8")

        async def exists(self, key: str) -> bool:
            with closing(self._connect()) as connection:
                row = connection.execute(
                    "SELECT 1 FROM pa_kv WHERE key = ?", (key,)
                ).fetchone()
            return row is not None

        async def delete(self, key: str) -> None:
            with closing(self._connect()) as connection:
                connection.execute("DELETE FROM pa_kv WHERE key = ?", (key,))
                connection.commit()

        async def get_by_prefix(self, prefix: str) -> dict[str, str | bytes]:
            with closing(self._connect()) as connection:
                rows = connection.execute(
                    "SELECT key, value, is_bytes FROM pa_kv WHERE substr(key, 1, ?) = ?",
                    (len(prefix), prefix),
                ).fetchall()
            result: dict[str, str | bytes] = {}
            for row in rows:
                raw = bytes(row["value"])
                result[str(row["key"])] = raw if int(row["is_bytes"]) else raw.decode("utf-8")
            return result

        async def delete_by_prefix(self, prefix: str, batch_size: int | None = None) -> None:
            _ = batch_size
            with closing(self._connect()) as connection:
                connection.execute(
                    "DELETE FROM pa_kv WHERE substr(key, 1, ?) = ?", (len(prefix), prefix)
                )
                connection.commit()

        async def mget(self, keys: list[str]) -> list[str | bytes | None]:
            return [await self.get(key) for key in keys]

        async def batch_delete(self, keys: list[str], batch_size: int | None = None) -> int:
            _ = batch_size
            count = 0
            with closing(self._connect()) as connection:
                for key in keys:
                    cursor = connection.execute("DELETE FROM pa_kv WHERE key = ?", (key,))
                    count += cursor.rowcount
                connection.commit()
            return count

        def pipeline(self) -> Any:
            return _UnusedPipeline(self)

        # CommitPort / BudgetPort --------------------------------------
        async def record(self, execution: Any, event: Any) -> None:
            with closing(self._connect()) as connection:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO pa_events (
                        event_id, namespace_id, agent_id, session_id, request_id,
                        execution_id, local_seq, event_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(event.event_id),
                        str(execution.namespace_id),
                        str(execution.agent_id),
                        str(execution.session_id),
                        str(execution.request_id),
                        str(execution.execution_id),
                        int(event.local_seq),
                        event.model_dump_json(),
                    ),
                )
                connection.commit()

        async def read_execution_log(self, execution: Any, execution_id: str) -> tuple[Any, ...]:
            with closing(self._connect()) as connection:
                rows = connection.execute(
                    """
                    SELECT event_json FROM pa_events
                    WHERE namespace_id = ? AND agent_id = ? AND session_id = ?
                      AND request_id = ? AND execution_id = ?
                    ORDER BY local_seq ASC
                    """,
                    (
                        str(execution.namespace_id),
                        str(execution.agent_id),
                        str(execution.session_id),
                        str(execution.request_id),
                        str(execution_id),
                    ),
                ).fetchall()
            return tuple(AgentEvent.model_validate_json(str(row["event_json"])) for row in rows)

        @staticmethod
        def _invocation(execution: Any, model_call_id: str) -> dict[str, Any]:
            base = InvocationRef.from_execution(execution).model_dump()
            return {**base, "model_call_id": model_call_id}

        async def admit(self, execution: Any, model_call_id: str) -> dict[str, Any]:
            result: dict[str, Any] = BudgetAdmission(
                **self._invocation(execution, model_call_id),
                status="admitted",
                reservation_ref=f"local-res-{uuid4().hex[:12]}",
            ).model_dump()
            return result

        async def report(self, execution: Any, model_call_id: str, usage: Any) -> dict[str, Any]:
            usage_data = (
                usage.model_dump()
                if hasattr(usage, "model_dump")
                else dict(usage)
                if isinstance(usage, dict)
                else {}
            )
            with closing(self._connect()) as connection:
                connection.execute(
                    """
                    INSERT INTO pa_budget (execution_id, model_call_id, usage_json)
                    VALUES (?, ?, ?)
                    ON CONFLICT(execution_id, model_call_id) DO UPDATE SET usage_json = excluded.usage_json
                    """,
                    (
                        str(execution.execution_id),
                        model_call_id,
                        json.dumps(usage_data, sort_keys=True, default=str),
                    ),
                )
                connection.commit()
            result: dict[str, Any] = BudgetReport(
                **self._invocation(execution, model_call_id),
                status="confirmed",
                receipt_ref=f"local-rcpt-{uuid4().hex[:12]}",
            ).model_dump()
            return result

        # Workspace access ports ----------------------------------------
        async def resolve_read_scope(self, execution: Any) -> Any:
            if self.workspace_root is None:
                raise RuntimeError("openjiuwen-persistent workspace root is not configured")
            return WorkspaceReadScope(
                status="allowed",
                agent_id=str(execution.agent_id),
                session_id=str(execution.session_id),
                workspace_root=self.workspace_root,
                allowed_roots=(self.workspace_root,),
                private_sessions_root=None,
                current_session_root=None,
                source_ref=str(execution.source_ref),
                policy_revision=str(execution.policy_revision),
                host_wide=False,
                principal_ref=str(execution.principal_ref),
            )

        async def resolve_write_scope(self, execution: Any) -> Any:
            if self.workspace_root is None or not self.workspace_writable:
                raise RuntimeError("openjiuwen-persistent workspace is not writable")
            return WorkspaceWriteScope(
                status="allowed",
                agent_id=str(execution.agent_id),
                session_id=str(execution.session_id),
                workspace_root=self.workspace_root,
                allowed_write_roots=(self.workspace_root,),
                private_sessions_root=None,
                current_session_root=None,
                source_ref=str(execution.source_ref),
                policy_revision=str(execution.policy_revision),
                host_wide=False,
                principal_ref=str(execution.principal_ref),
            )

        # Host helpers --------------------------------------------------
        async def clear_session(self, agent_id: str, session_id: str) -> None:
            prefix = session_key_prefix(agent_id, session_id)
            await self.delete_by_prefix(prefix)
            with closing(self._connect()) as connection:
                connection.execute(
                    "DELETE FROM pa_events WHERE agent_id = ? AND session_id = ?",
                    (agent_id, session_id),
                )
                connection.commit()

    return SQLitePersistentHost(db_path)


__all__ = ["create_persistent_host"]
