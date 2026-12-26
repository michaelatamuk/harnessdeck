"""``ThreadMetadata`` value object."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ThreadMetadata:
    """Read-only native thread/session metadata for adapters that expose it."""

    native_id: str | None = None
    title: str | None = None
    source: str | None = None
    thread_source: str | None = None
    preview: str | None = None
    cwd: str | None = None
    model: str | None = None
    model_provider: str | None = None
    forked_from: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "extra", dict(self.extra))


__all__ = ["ThreadMetadata"]
