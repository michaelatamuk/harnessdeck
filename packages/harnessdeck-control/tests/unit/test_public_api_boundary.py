"""Control must import HarnessDeck Core through its public top-level API only."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("harnessdeck."):
                    found.append(f"{path}:{node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.startswith("harnessdeck."):
                found.append(f"{path}:{node.lineno}: from {module} import ...")
    return found


def test_control_imports_only_public_harnessdeck_api() -> None:
    files = [
        *sorted((PACKAGE_ROOT / "src").rglob("*.py")),
        *sorted((PACKAGE_ROOT / "tests").rglob("*.py")),
        *sorted((PACKAGE_ROOT / "examples").rglob("*.py")),
    ]
    violations = [item for path in files for item in _violations(path)]
    assert not violations, "non-public HarnessDeck imports in Control:\n" + "\n".join(violations)
