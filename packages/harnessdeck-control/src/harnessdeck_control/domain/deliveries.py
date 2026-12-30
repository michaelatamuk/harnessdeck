"""Delivery receipt value objects for task results and future artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class DeliveryStatus(StrEnum):
    """Lifecycle status of one delivery receipt."""

    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    """A durable delivery record separate from task execution."""

    id: str
    task_id: str
    kind: str
    status: DeliveryStatus
    attempt: int
    payload: Mapping[str, Any] = field(default_factory=dict)
    created_at: str = ""
    delivered_at: str | None = None
    receipt: str | None = None
    failure_reason: str | None = None


__all__ = ["DeliveryRecord", "DeliveryStatus"]
