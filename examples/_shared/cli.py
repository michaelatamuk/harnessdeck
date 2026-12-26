"""Harness selection arguments and adapter-owned scenario loading."""

from __future__ import annotations

import argparse
import importlib
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from harnessdeck import Capability, Runtime


@dataclass(frozen=True, slots=True)
class Scenario:
    """Keyword arguments for ``Runtime.open`` plus the prompts to run."""

    open_kwargs: dict[str, Any]
    prompts: tuple[str, ...] = ()


def add_harness_argument(parser: argparse.ArgumentParser, harnesses: Sequence[str]) -> None:
    """Add ``--harness`` using registered names; default to mock if present."""

    choices = tuple(harnesses)
    if not choices:
        raise SystemExit("No harness adapters are registered.")
    env_default = os.getenv("HARNESSDECK_EXAMPLE_HARNESS", "")
    default = env_default if env_default in choices else ("mock" if "mock" in choices else choices[0])
    parser.add_argument(
        "--harness",
        choices=choices,
        default=default,
        help=f"harness adapter to run (default: {default})",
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


def load_scenario(runtime: Runtime, harness: str, name: str, **options: Any) -> Scenario:
    """Load one scenario from the adapter package's optional example_profile."""

    adapter = runtime.registry.get(harness)
    module = _example_profile_module(adapter, harness)
    scenario_fn = getattr(module, "scenario", None)
    if not callable(scenario_fn):
        raise SystemExit(f"Harness {harness!r} has no usable example profile for {name!r}.")
    try:
        data = scenario_fn(name, **options)
    except (KeyError, ValueError) as exc:
        raise SystemExit(f"Harness {harness!r}: {exc}") from None
    if not isinstance(data, dict) or "open_kwargs" not in data:
        raise SystemExit(f"Harness {harness!r} returned an invalid example profile for {name!r}.")
    return Scenario(open_kwargs=dict(data["open_kwargs"]), prompts=tuple(data.get("prompts", ())))


def _example_profile_module(adapter: Any, harness: str) -> Any:
    override = getattr(adapter, "example_profile", None)
    if override is not None:
        return importlib.import_module(override) if isinstance(override, str) else override
    module_name = type(adapter).__module__
    package = module_name.rsplit(".", 1)[0] if "." in module_name else module_name
    candidate = f"{package}.example_profile"
    try:
        return importlib.import_module(candidate)
    except ModuleNotFoundError:
        raise SystemExit(
            f"Harness {harness!r} does not provide an example profile module ({candidate})."
        ) from None


__all__ = [
    "Scenario",
    "add_capable_harness_argument",
    "add_harness_argument",
    "capable_harnesses",
    "load_scenario",
]
