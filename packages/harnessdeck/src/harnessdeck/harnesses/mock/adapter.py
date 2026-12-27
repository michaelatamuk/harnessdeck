"""Mock harness adapter: deterministic in-memory harness for tests and demos."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...core.errors.system.configuration_error import ConfigurationError
from .harness import MockHarness
from .metadata import MOCK_HARNESS_INFO
from .session_state import MockSessionState


class MockAdapter:
    """Factory for deterministic mock harnesses sharing one session store."""

    info = MOCK_HARNESS_INFO

    def __init__(self) -> None:
        self._sessions: dict[str, MockSessionState] = {}

    def create(self, config: Mapping[str, Any] | None = None) -> MockHarness:
        values = dict(config or {})
        unknown = sorted(set(values) - {"event_buffer_capacity", "chunk_delay"})
        if unknown:
            raise ConfigurationError(f"unknown mock harness config keys: {', '.join(unknown)}")
        capacity = values.get("event_buffer_capacity", 1024)
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ConfigurationError("event_buffer_capacity must be a positive integer")
        delay = values.get("chunk_delay", 0.001)
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or delay < 0:
            raise ConfigurationError("chunk_delay must be a non-negative number")
        return MockHarness(
            adapter=self,
            event_buffer_capacity=capacity,
            chunk_delay=float(delay),
        )
