"""Adapter conformance profile contract.

An adapter author supplies a small profile that maps the standard conformance
scenario names to harness instances, contexts, prompts, and expected textual
outcomes. The checks in ``harnessdeck.testing.checks`` consume only this
interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ..core.models.harness.harness_context import HarnessContext
from ..core.protocols.harness_adapter import HarnessAdapter


@dataclass(frozen=True, slots=True)
class ConformanceScenario:
    """One prepared harness scenario consumed by a conformance check."""

    adapter: HarnessAdapter
    context: HarnessContext
    prompt: str
    expected_text: str | None = None
    follow_up_prompt: str | None = None
    follow_up_expected_text: str | None = None
    fresh_expected_text: str | None = None
    steer_prompt: str | None = None
    steer_expected_contains: str | None = None
    error_codes: tuple[str, ...] = ()
    model_ids: tuple[str, ...] = ()
    default_model: str | None = None
    target_model: str | None = None
    supports_effort: bool = False


class ConformanceProfile(ABC):
    """Adapter-owned scenario factory for the reusable conformance checks."""

    harness_name: str

    @abstractmethod
    def scenario(self, kind: str, **context_overrides: Any) -> ConformanceScenario:
        """Return a fresh scenario for ``kind`` with optional context overrides."""

    def release_slow(self) -> None:
        """Unblock any external slow fixture (for example a fake model server)."""

        return None


__all__ = ["ConformanceProfile", "ConformanceScenario"]
