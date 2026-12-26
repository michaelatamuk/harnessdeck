"""ACP client filesystem callbacks confined to the session workspace roots."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..transport.rpc import AcpRpcError

if TYPE_CHECKING:
    from ..connection import AcpConnection


def _require_session(connection: AcpConnection, params: dict[str, Any]) -> str:
    session_id = params.get("sessionId")
    if not isinstance(session_id, str) or not session_id:
        raise AcpRpcError(-32602, "fs request requires a non-empty sessionId")
    if connection.session_id is None or session_id != connection.session_id:
        raise AcpRpcError(-32002, "Resource not found", {"sessionId": session_id})
    return session_id


def _require_absolute_path(params: dict[str, Any]) -> str:
    raw = params.get("path")
    if not isinstance(raw, str) or not raw.strip():
        raise AcpRpcError(-32602, "fs request requires a non-empty path")
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        raise AcpRpcError(-32602, "fs path must be absolute")
    return raw


def _resolve_in_roots(connection: AcpConnection, raw_path: str) -> Path:
    resolved = Path(raw_path).expanduser().resolve(strict=False)
    for root in connection.session_roots():
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        return resolved
    raise AcpRpcError(-32602, "fs path is outside the session workspace")


def _optional_int(params: dict[str, Any], key: str, minimum: int) -> int | None:
    value = params.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise AcpRpcError(-32602, f"fs {key} must be an integer >= {minimum}")
    return value


async def handle_read_text_file(
    connection: AcpConnection, params: dict[str, Any]
) -> dict[str, Any]:
    _require_session(connection, params)
    raw_path = _require_absolute_path(params)
    path = _resolve_in_roots(connection, raw_path)
    line = _optional_int(params, "line", 1)
    limit = _optional_int(params, "limit", 0)
    if not path.is_file():
        raise AcpRpcError(-32002, "Resource not found")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise AcpRpcError(-32603, f"could not read text file: {type(exc).__name__}") from None
    if line is None and limit is None:
        return {"content": text}
    lines = text.splitlines(keepends=True)
    start = (line or 1) - 1
    selected = lines[start:] if limit is None else lines[start : start + limit]
    return {"content": "".join(selected)}


async def handle_write_text_file(
    connection: AcpConnection, params: dict[str, Any]
) -> dict[str, Any]:
    _require_session(connection, params)
    raw_path = _require_absolute_path(params)
    path = _resolve_in_roots(connection, raw_path)
    content = params.get("content")
    if not isinstance(content, str):
        raise AcpRpcError(-32602, "fs write requires a string content")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise AcpRpcError(-32603, f"could not write text file: {type(exc).__name__}") from None
    return {}


__all__ = ["handle_read_text_file", "handle_write_text_file"]
