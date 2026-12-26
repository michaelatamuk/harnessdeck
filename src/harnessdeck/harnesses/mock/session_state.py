"""Session state persisted by the mock adapter across harness cycles."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class MockSessionState:
    """State that survives across harness cycles through the adapter store."""

    session_id: str
    memory: str | None = None
    model: str = "mock-fast"
    effort: str | None = None
    history: list[dict[str, str]] = field(default_factory=list)
