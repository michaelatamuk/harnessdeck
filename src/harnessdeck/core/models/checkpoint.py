"""``Checkpoint`` value object."""

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """Opaque, versioned resume token for one native harness session.

    Only the harness adapter that created a checkpoint may interpret ``data``.
    Hosts may store and pass it back, but must never inspect it to emulate a
    session.
    """

    harness: str
    harness_version: str
    agent_id: str
    host_session_id: str
    native_session_id: str | None
    sequence: int
    schema_version: str = "1"
    data: Mapping[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if not self.harness.strip():
            raise ValueError("checkpoint harness must not be empty")
        if not self.agent_id.strip():
            raise ValueError("checkpoint agent_id must not be empty")
        if not self.host_session_id.strip():
            raise ValueError("checkpoint host_session_id must not be empty")
        if self.sequence < 1:
            raise ValueError("checkpoint sequence must be positive")
