"""Harness selection helpers for generic examples."""

from __future__ import annotations

import argparse
import os
from collections.abc import Sequence

from harnessdeck import Capability, Runtime

HARNESS_CHOICES = ("mock", "openjiuwen")
DEFAULT_HARNESS = "mock"


def add_harness_argument(parser: argparse.ArgumentParser) -> None:
    """Add ``--harness`` with optional HARNESSDECK_EXAMPLE_HARNESS default."""

    parser.add_argument(
        "--harness",
        choices=HARNESS_CHOICES,
        default=os.getenv("HARNESSDECK_EXAMPLE_HARNESS", DEFAULT_HARNESS),
        help="harness adapter to run (default: mock, or HARNESSDECK_EXAMPLE_HARNESS)",
    )


def capable_harnesses(runtime: Runtime, capability: Capability | str) -> tuple[str, ...]:
    """Return registered harness names that advertise ``capability``."""

    wanted = Capability(capability)
    return tuple(name for name, info in runtime.infos().items() if info.supports(wanted))


def add_capable_harness_argument(
    parser: argparse.ArgumentParser,
    available: Sequence[str],
    *,
    capability_label: str,
) -> None:
    """Add ``--harness`` restricted to harnesses that support a capability."""

    choices = tuple(available)
    if not choices:
        raise SystemExit(f"No registered harness supports {capability_label}.")
    env_default = os.getenv("HARNESSDECK_EXAMPLE_HARNESS", "")
    default = env_default if env_default in choices else choices[0]
    parser.add_argument(
        "--harness",
        choices=choices,
        default=default,
        help=f"harness adapter that supports {capability_label} (default: {default})",
    )


__all__ = [
    "DEFAULT_HARNESS",
    "HARNESS_CHOICES",
    "add_capable_harness_argument",
    "add_harness_argument",
    "capable_harnesses",
]
