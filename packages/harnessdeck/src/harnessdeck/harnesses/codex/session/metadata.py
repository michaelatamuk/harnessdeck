"""Parse Codex thread payloads into portable ``ThreadMetadata``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.models.harness.thread_metadata import ThreadMetadata
from ..support.serialization import compact_json


def parse_thread_metadata(thread: Mapping[str, Any]) -> ThreadMetadata:
    """Build ThreadMetadata from a Codex ``Thread`` object."""

    source = _source_text(thread.get("source"))
    extra: dict[str, Any] = {}
    for key in ("gitInfo", "environments", "historyMode"):
        value = thread.get(key)
        if value is not None:
            extra[key] = value
    return ThreadMetadata(
        native_id=_text(thread.get("id")),
        title=_text(thread.get("name")),
        source=source,
        thread_source=_text(thread.get("threadSource")),
        preview=_text(thread.get("preview")),
        cwd=_text(thread.get("cwd")),
        model=_text(thread.get("model")),
        model_provider=_text(thread.get("modelProvider")),
        forked_from=_text(thread.get("forkedFromId")),
        extra=extra,
    )


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _source_text(value: Any) -> str | None:
    if isinstance(value, str):
        return value or None
    if isinstance(value, Mapping):
        custom = value.get("custom")
        if isinstance(custom, str) and custom:
            return custom
        return compact_json(value)
    return None


__all__ = ["parse_thread_metadata"]
