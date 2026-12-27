"""Verify the HarnessDeck Core / Control import boundary.

Core must never import Control. Control may import only the public top-level
``harnessdeck`` package, never ``harnessdeck.<submodule>``.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "packages" / "harnessdeck"
CONTROL = ROOT / "packages" / "harnessdeck-control"


def _python_files(root: Path) -> Iterator[Path]:
    for directory in ("src", "tests", "examples"):
        base = root / directory
        if base.exists():
            yield from sorted(base.rglob("*.py"))


def _control_violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("harnessdeck."):
                    found.append(
                        f"{path.relative_to(ROOT)}:{node.lineno}: "
                        f"Control imports non-public module ({alias.name})"
                    )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.startswith("harnessdeck."):
                found.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}: "
                    f"Control imports non-public module (from {module} import ...)"
                )
    return found


def _core_violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            if name == "harnessdeck_control" or name.startswith("harnessdeck_control."):
                found.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}: "
                    f"Core imports Control ({name})"
                )
    return found


def main() -> int:
    violations = [
        *(item for path in _python_files(CORE) for item in _core_violations(path)),
        *(item for path in _python_files(CONTROL) for item in _control_violations(path)),
    ]
    if violations:
        print("HarnessDeck boundary violations:")
        print("\n".join(violations))
        return 1
    print("HarnessDeck boundary check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
