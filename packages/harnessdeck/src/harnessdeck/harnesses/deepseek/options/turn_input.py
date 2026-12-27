"""Convert portable HarnessInput content into DeepSeek SDK content blocks."""

from __future__ import annotations

import base64
import mimetypes
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..support.serialization import compact_json, json_safe

_IMAGE_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
_BLOCK_TYPES = frozenset({"text", "image"})


def build_prompt_blocks(
    content: Any,
    *,
    instructions: str = "",
    cwd: str | None = None,
) -> list[dict[str, Any]]:
    """Return DeepSeek content blocks for one prompt (instructions first)."""

    blocks: list[dict[str, Any]] = []
    if instructions.strip():
        blocks.append({"type": "text", "text": instructions.strip()})
    blocks.extend(_content_blocks(content, cwd=cwd))
    if not blocks:
        raise _input_error("prompt content must not be empty")
    return blocks


def _content_blocks(content: Any, *, cwd: str | None) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, Mapping):
        if content.get("type") in _BLOCK_TYPES or content.get("type") in {
            "local_image",
            "localImage",
        }:
            return [_normalize_block(content, cwd=cwd)]
        return _mapping_blocks(content, cwd=cwd)
    if isinstance(content, Sequence) and not isinstance(content, (bytes, bytearray)):
        blocks: list[dict[str, Any]] = []
        for entry in content:
            if isinstance(entry, str):
                blocks.append({"type": "text", "text": entry})
            elif isinstance(entry, Mapping):
                blocks.append(_normalize_block(entry, cwd=cwd))
            else:
                raise _input_error("prompt content parts must be strings or block mappings")
        if blocks:
            return blocks
        if not content:
            raise _input_error("prompt content must not be empty")
    return [{"type": "text", "text": compact_json(json_safe(content))}]


def _mapping_blocks(content: Mapping[str, Any], *, cwd: str | None) -> list[dict[str, Any]]:
    if content.get("type") is not None:
        raise _input_error(f"unsupported deepseek content block type: {content.get('type')!r}")
    blocks: list[dict[str, Any]] = []
    text = content.get("text", content.get("prompt"))
    if text is not None:
        if not isinstance(text, str):
            raise _input_error("prompt content text must be a string")
        blocks.append({"type": "text", "text": text})
    images = content.get("images", content.get("attachments", ()))
    if isinstance(images, (str, Mapping)):
        images = [images]
    if isinstance(images, Sequence) and not isinstance(images, (bytes, bytearray)):
        for entry in images:
            blocks.append(_attachment_block(entry, cwd=cwd))
    if blocks:
        return blocks
    raise _input_error("prompt content mapping needs text or images/attachments")


def _attachment_block(entry: Any, *, cwd: str | None) -> dict[str, Any]:
    if isinstance(entry, str):
        return _local_image_block(entry, cwd=cwd)
    if not isinstance(entry, Mapping):
        raise _input_error("prompt image attachments must be paths or mappings")
    if entry.get("type") in {"image", "local_image", "localImage"}:
        return _normalize_block(entry, cwd=cwd)
    if isinstance(entry.get("data"), str) and isinstance(entry.get("mimeType"), str):
        return {
            "type": "image",
            "data": entry["data"],
            "mimeType": entry["mimeType"],
        }
    path = entry.get("path", entry.get("local_path"))
    if isinstance(path, str) and path.strip():
        return _local_image_block(path, cwd=cwd)
    raise _input_error("prompt image attachment needs data+mimeType or path")


def _normalize_block(block: Mapping[str, Any], *, cwd: str | None) -> dict[str, Any]:
    kind = block.get("type")
    if kind == "text":
        text = block.get("text")
        if not isinstance(text, str):
            raise _input_error("text content block requires a string text field")
        return {"type": "text", "text": text}
    if kind in {"local_image", "localImage"}:
        path = block.get("path")
        if not isinstance(path, str) or not path.strip():
            raise _input_error("local image block requires a non-empty path")
        return _local_image_block(path, cwd=cwd)
    if kind == "image":
        data = block.get("data")
        mime = block.get("mimeType", block.get("mime_type"))
        if isinstance(data, str) and isinstance(mime, str):
            if mime not in set(_IMAGE_MIME_BY_SUFFIX.values()):
                raise _input_error(f"unsupported deepseek image mimeType: {mime!r}")
            return {"type": "image", "data": data, "mimeType": mime}
        path = block.get("path")
        if isinstance(path, str) and path.strip():
            return _local_image_block(path, cwd=cwd)
        raise _input_error("image content block requires data+mimeType or path")
    raise _input_error(f"unsupported deepseek content block type: {kind!r}")


def _local_image_block(path: str, *, cwd: str | None) -> dict[str, Any]:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute() and cwd:
        candidate = Path(cwd) / candidate
    try:
        resolved = candidate.resolve()
        mime = _IMAGE_MIME_BY_SUFFIX.get(resolved.suffix.lower()) or mimetypes.guess_type(
            resolved.name
        )[0]
        if mime not in set(_IMAGE_MIME_BY_SUFFIX.values()):
            raise _input_error(
                "deepseek local image must be png, jpeg, webp, or gif"
            )
        encoded = base64.b64encode(resolved.read_bytes()).decode("ascii")
    except OSError as exc:
        raise _input_error(f"could not read deepseek image attachment: {type(exc).__name__}") from None
    return {"type": "image", "data": encoded, "mimeType": mime}


def _input_error(message: str) -> HarnessTurnError:
    return HarnessTurnError(message, code="deepseek_invalid_input", category="harness")


__all__ = ["build_prompt_blocks"]
