"""Convert portable HarnessInput content into ACP ContentBlocks."""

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
_BLOCK_TYPES = frozenset(
    {"text", "image", "audio", "resource", "resource_link", "local_image", "localImage"}
)


def build_prompt_blocks(
    content: Any,
    *,
    instructions: str = "",
    cwd: str | None = None,
) -> list[dict[str, Any]]:
    """Return ACP prompt content blocks (instructions first when supplied)."""

    blocks: list[dict[str, Any]] = []
    if instructions.strip():
        blocks.append({"type": "text", "text": instructions.strip()})
    blocks.extend(content_blocks(content, cwd=cwd))
    if not blocks:
        raise _input_error("prompt content must not be empty")
    return blocks


def content_blocks(content: Any, *, cwd: str | None) -> list[dict[str, Any]]:
    """Convert one HarnessInput content value into ACP content blocks."""

    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, Mapping):
        if content.get("type") in _BLOCK_TYPES:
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
        raise _input_error(f"unsupported acp content block type: {content.get('type')!r}")
    blocks: list[dict[str, Any]] = []
    text = content.get("text", content.get("prompt"))
    if text is not None:
        if not isinstance(text, str):
            raise _input_error("prompt content text must be a string")
        blocks.append({"type": "text", "text": text})
    attachments = content.get("images", content.get("attachments", ()))
    if isinstance(attachments, (str, Mapping)):
        attachments = [attachments]
    if isinstance(attachments, Sequence) and not isinstance(attachments, (bytes, bytearray)):
        for entry in attachments:
            blocks.append(_attachment_block(entry, cwd=cwd))
    if blocks:
        return blocks
    if content.get("uri") is not None:
        return [_normalize_block({"type": "resource_link", **content}, cwd=cwd)]
    raise _input_error("prompt content mapping needs text, images/attachments, or a resource")


def _attachment_block(entry: Any, *, cwd: str | None) -> dict[str, Any]:
    if isinstance(entry, str):
        return _local_image_block(entry, cwd=cwd)
    if not isinstance(entry, Mapping):
        raise _input_error("prompt attachments must be paths or mappings")
    if entry.get("type") in _BLOCK_TYPES:
        return _normalize_block(entry, cwd=cwd)
    if isinstance(entry.get("data"), str) and isinstance(entry.get("mimeType"), str):
        mime = entry["mimeType"]
        kind = "audio" if mime.startswith("audio/") else "image"
        return {"type": kind, "data": entry["data"], "mimeType": mime}
    path = entry.get("path", entry.get("local_path"))
    if isinstance(path, str) and path.strip():
        return _local_image_block(path, cwd=cwd)
    raise _input_error("prompt attachment needs data+mimeType or path")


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
    if kind in {"image", "audio"}:
        data = block.get("data")
        mime = block.get("mimeType", block.get("mime_type"))
        if isinstance(data, str) and isinstance(mime, str) and mime:
            expected = "image/" if kind == "image" else "audio/"
            if not mime.startswith(expected):
                raise _input_error(f"acp {kind} block requires a {expected}* mimeType")
            normalized: dict[str, Any] = {"type": kind, "data": data, "mimeType": mime}
            uri = block.get("uri")
            if kind == "image" and isinstance(uri, str) and uri:
                normalized["uri"] = uri
            return normalized
        path = block.get("path")
        if kind == "image" and isinstance(path, str) and path.strip():
            return _local_image_block(path, cwd=cwd)
        raise _input_error(f"{kind} content block requires data+mimeType or path")
    if kind == "resource":
        resource = block.get("resource")
        if not isinstance(resource, Mapping):
            raise _input_error("resource content block requires a resource mapping")
        uri = resource.get("uri")
        if not isinstance(uri, str) or not uri.strip():
            raise _input_error("resource content block requires a non-empty uri")
        normalized_resource: dict[str, Any] = {"uri": uri}
        mime = resource.get("mimeType")
        if mime is not None:
            if not isinstance(mime, str) or not mime.strip():
                raise _input_error("resource mimeType must be a non-empty string")
            normalized_resource["mimeType"] = mime
        text = resource.get("text")
        blob = resource.get("blob")
        if isinstance(text, str):
            normalized_resource["text"] = text
        elif isinstance(blob, str):
            normalized_resource["blob"] = blob
        else:
            raise _input_error("resource content block requires text or blob content")
        return {"type": "resource", "resource": normalized_resource}
    if kind == "resource_link":
        uri = block.get("uri")
        name = block.get("name")
        if not isinstance(uri, str) or not uri.strip():
            raise _input_error("resource_link block requires a non-empty uri")
        if not isinstance(name, str) or not name.strip():
            raise _input_error("resource_link block requires a non-empty name")
        normalized_link: dict[str, Any] = {"type": "resource_link", "uri": uri, "name": name}
        for key in ("title", "description", "mimeType"):
            value = block.get(key)
            if isinstance(value, str) and value:
                normalized_link[key] = value
        size = block.get("size")
        if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
            normalized_link["size"] = size
        return normalized_link
    raise _input_error(f"unsupported acp content block type: {kind!r}")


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
            raise _input_error("acp local image must be png, jpeg, webp, or gif")
        encoded = base64.b64encode(resolved.read_bytes()).decode("ascii")
    except OSError as exc:
        raise _input_error(f"could not read acp image attachment: {type(exc).__name__}") from None
    return {"type": "image", "data": encoded, "mimeType": mime}


def validate_prompt_capabilities(
    blocks: Sequence[Mapping[str, Any]], agent_capabilities: Mapping[str, Any]
) -> None:
    """Fail loudly when prompt blocks need capabilities the agent did not advertise."""

    prompt_caps = agent_capabilities.get("promptCapabilities")
    caps = prompt_caps if isinstance(prompt_caps, Mapping) else {}
    requirements = {
        "image": ("image", "image"),
        "audio": ("audio", "audio"),
        "resource": ("embeddedContext", "embedded context (resource)"),
    }
    for block in blocks:
        kind = block.get("type")
        if kind in {"text", "resource_link"}:
            continue
        requirement = requirements.get(str(kind))
        if requirement is None:
            raise _input_error(f"unsupported acp content block type: {kind!r}")
        cap_key, label = requirement
        if caps.get(cap_key) is not True:
            raise HarnessTurnError(
                f"ACP agent does not advertise promptCapabilities.{cap_key} for {label} content",
                code="acp_unsupported_content",
                category="harness",
            )


def _input_error(message: str) -> HarnessTurnError:
    return HarnessTurnError(message, code="acp_invalid_input", category="harness")


__all__ = ["build_prompt_blocks", "content_blocks", "validate_prompt_capabilities"]
