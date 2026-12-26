"""Packaged reusable conformance helpers and checks for HarnessDeck adapters.

Adapter authors implement :class:`ConformanceProfile`, then run
:func:`run_conformance` (or the individual checks in
``harnessdeck.testing.checks``) against their adapter.
"""

from .assertions import (
    answer_deltas,
    answer_text,
    assert_harness_state,
    assert_turn_invariants,
    collect_turn,
    final_outputs,
    terminal_of,
)
from .conformance import ConformanceProfile, ConformanceScenario
from .runner import ALL_CHECKS, Check, ConformanceReport, run_conformance

__all__ = [
    "ALL_CHECKS",
    "Check",
    "ConformanceProfile",
    "ConformanceReport",
    "ConformanceScenario",
    "answer_deltas",
    "answer_text",
    "assert_harness_state",
    "assert_turn_invariants",
    "collect_turn",
    "final_outputs",
    "run_conformance",
    "terminal_of",
]
