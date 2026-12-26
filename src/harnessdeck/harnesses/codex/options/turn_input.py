"""Convert portable HarnessInput content into Codex turn/start input items."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..support.serialization import json_safe

_ITEM_TYPES = frozenset(
    {"text", "image", "localImage", "local_image", "localAudio", "local_audio", "audio", "skill", "mention"}
)


def build_turn_input(content: Any, *, cwd: str | None = None) -> list[dict[str, Any]]:
    """Return a non-lossy Codex input array for one harness turn."""

    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, Mapping):
        if content.get("type") in _ITEM_TYPES:
            return [_normalize_item(content, cwd=cwd)]
        return _mapping_input(content, cwd=cwd)
    if isinstance(content, Sequence) and not isinstance(content, (bytes, bytearray)):
        parts: list[dict[str, Any]] = []
        for entry in content:
            if isinstance(entry, str):
                parts.append({"type": "text", "text": entry})
            elif isinstance(entry, Mapping):
                parts.append(_normalize_item(entry, cwd=cwd))
            else:
                raise _input_error("turn content parts must be strings or codex input item mappings")
        if parts:
            return parts
    rendered = json.dumps(json_safe(content), ensure_ascii=False, separators=(",", ":"))
    return [{"type": "text", "text": rendered}]


def _mapping_input(content: Mapping[str, Any], *, cwd: str | None) -> list[dict[str, Any]]:
    if content.get("type") is not None:
        raise _input_error(f"unsupported codex input item type: {content.get('type')!r}")
    parts: list[dict[str, Any]] = []
    text = content.get("text", content.get("prompt"))
    if text is not None:
        if not isinstance(text, str):
            raise _input_error("turn content text must be a string")
        parts.append({"type": "text", "text": text})
    attachments = content.get("images", content.get("attachments", ()))
    if isinstance(attachments, (str, Mapping)):
        attachments = [attachments]
    if isinstance(attachments, Sequence) and not isinstance(attachments, (bytes, bytearray)):
        for entry in attachments:
            parts.append(_attachment_item(entry, cwd=cwd))
    if parts:
        return parts
    raise _input_error(
        "turn content mapping must be a codex input item, contain text, or contain images/attachments"
    )


def _attachment_item(entry: Any, *, cwd: str | None) -> dict[str, Any]:
    if isinstance(entry, str):
        return {"type": "localImage", "path": _resolve_path(entry, cwd)}
    if not isinstance(entry, Mapping):
        raise _input_error("turn image attachments must be paths or mappings")
    if entry.get("type") in _ITEM_TYPES:
        return _normalize_item(entry, cwd=cwd)
    if isinstance(entry.get("url"), str):
        return {"type": "image", "url": entry["url"]}
    file_id = entry.get("file_id", entry.get("fileId"))
    if isinstance(file_id, str) and file_id:
        return {"type": "image", "fileId": file_id}
    path = entry.get("path", entry.get("local_path"))
    if isinstance(path, str) and path.strip():
        return {"type": "localImage", "path": _resolve_path(path, cwd)}
    raise _input_error("turn image attachment mapping needs url, file_id, or path")


def _normalize_item(item: Mapping[str, Any], *, cwd: str | None) -> dict[str, Any]:
    kind = item.get("type")
    if kind == "text":
        text = item.get("text")
        if not isinstance(text, str):
            raise _input_error("text input item requires a string text field")
        normalized: dict[str, Any] = {"type": "text", "text": text}
        if isinstance(item.get("text_elements"), list):
            normalized["text_elements"] = list(item["text_elements"])
        return normalized
    if kind in {"localImage", "local_image"}:
        path = _require_text(item, "path", "localImage input item")
        return _with_detail({"type": "localImage", "path": _resolve_path(path, cwd)}, item)
    if kind in {"localAudio", "local_audio"}:
        path = _require_text(item, "path", "localAudio input item")
        return {"type": "localAudio", "path": _resolve_path(path, cwd)}
    if kind in {"image", "audio"}:
        target = "image" if kind == "image" else "audio"
        if isinstance(item.get("url"), str) and item["url"]:
            return _with_detail({"type": target, "url": item["url"]}, item)
        file_id = item.get("fileId", item.get("file_id"))
        if isinstance(file_id, str) and file_id:
            return _with_detail({"type": target, "fileId": file_id}, item)
        raise _input_error(f"{kind} input item requires url or fileId")
    if kind == "skill":
        name = _require_text(item, "name", "skill input item")
        path = _require_text(item, "path", "skill input item")
        return {"type": "skill", "name": name, "path": _resolve_path(path, cwd)}
    if kind == "mention":
        name = _require_text(item, "name", "mention input item")
        path = _require_text(item, "path", "mention input item")
        return {"type": "mention", "name": name, "path": path}
    raise _input_error(f"unsupported codex input item type: {kind!r}")


def _with_detail(item: dict[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    detail = source.get("detail")
    if isinstance(detail, str) and detail:
        item["detail"] = detail
    return item


def _require_text(item: Mapping[str, Any], key: str, label: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _input_error(f"{label} requires a non-empty {key} string")
    return value


def _resolve_path(path: str, cwd: str | None) -> str:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute() and cwd:
        candidate = Path(cwd) / candidate
    return str(candidate.resolve())


def _input_error(message: str) -> HarnessTurnError:
    return HarnessTurnError(message, code="codex_invalid_input", category="harness")


__all__ = ["build_turn_input"]
