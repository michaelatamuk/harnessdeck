"""Public package re-exports stay importable after module reorganization."""

from __future__ import annotations

import importlib

PACKAGES = (
    "harnessdeck",
    "harnessdeck.cli",
    "harnessdeck.core",
    "harnessdeck.core.enums",
    "harnessdeck.core.enums.lifecycle",
    "harnessdeck.core.enums.operations",
    "harnessdeck.core.errors",
    "harnessdeck.core.errors.harness",
    "harnessdeck.core.errors.system",
    "harnessdeck.core.events",
    "harnessdeck.core.events.activity",
    "harnessdeck.core.events.envelope",
    "harnessdeck.core.events.lifecycle",
    "harnessdeck.core.events.output",
    "harnessdeck.core.events.telemetry",
    "harnessdeck.core.interactions",
    "harnessdeck.core.models",
    "harnessdeck.core.models.harness",
    "harnessdeck.core.models.mcp",
    "harnessdeck.core.models.model",
    "harnessdeck.core.models.skills",
    "harnessdeck.core.models.tools",
    "harnessdeck.core.models.turn",
    "harnessdeck.core.protocols",
    "harnessdeck.harnesses",
    "harnessdeck.harnesses.mock",
    "harnessdeck.harnesses.openjiuwen",
    "harnessdeck.harnesses.openjiuwen.mcp",
    "harnessdeck.harnesses.openjiuwen.streaming",
    "harnessdeck.harnesses.openjiuwen.support",
    "harnessdeck.runtime",
    "harnessdeck.runtime.facade",
    "harnessdeck.runtime.supervision",
)


def test_public_package_exports_exist() -> None:
    missing: list[str] = []
    for package_name in PACKAGES:
        package = importlib.import_module(package_name)
        for name in getattr(package, "__all__", ()):
            if not hasattr(package, name):
                missing.append(f"{package_name}.{name}")
    assert not missing, f"missing public exports: {missing}"
