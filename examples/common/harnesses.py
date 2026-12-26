"""Harness selection and openJiuwen environment setup for general examples."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from typing import Any

from harnessdeck import Capability, Runtime

HARNESS_CHOICES = ("mock", "openjiuwen")
DEFAULT_HARNESS = "mock"
OPENJIUWEN_ENV = ("OPENJIUWEN_MODEL_NAME", "OPENJIUWEN_API_KEY", "OPENJIUWEN_API_BASE")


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
    return tuple(
        name for name, info in runtime.infos().items() if info.supports(wanted)
    )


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


def openjiuwen_config(**overrides: Any) -> dict[str, Any]:
    """Build openJiuwen adapter config from OPENJIUWEN_* variables.

    The API key is read only from the environment and never printed.
    """

    missing = [name for name in OPENJIUWEN_ENV if not os.getenv(name)]
    if missing:
        print("Missing openJiuwen environment variables: " + ", ".join(missing), file=sys.stderr)
        print(
            "Set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE first.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    config: dict[str, Any] = {
        "model_name": os.environ["OPENJIUWEN_MODEL_NAME"],
        "model_provider": os.getenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI"),
        "api_key": os.environ["OPENJIUWEN_API_KEY"],
        "api_base": os.environ["OPENJIUWEN_API_BASE"],
        "verify_ssl": True,
    }
    config.update(overrides)
    return config


def openjiuwen_model_ids() -> list[str]:
    """Return the primary model plus optional OPENJIUWEN_ALT_MODEL for demos."""

    primary = os.environ.get("OPENJIUWEN_MODEL_NAME", "").strip()
    if not primary:
        return []
    alt = os.getenv("OPENJIUWEN_ALT_MODEL", "").strip()
    return [primary, alt] if alt and alt != primary else [primary]


__all__ = [
    "DEFAULT_HARNESS",
    "HARNESS_CHOICES",
    "OPENJIUWEN_ENV",
    "add_capable_harness_argument",
    "add_harness_argument",
    "capable_harnesses",
    "openjiuwen_config",
    "openjiuwen_model_ids",
]
