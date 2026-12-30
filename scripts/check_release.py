"""Check package release metadata without publishing anything."""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    "harnessdeck": ROOT / "packages" / "harnessdeck",
    "harnessdeck-control": ROOT / "packages" / "harnessdeck-control",
}


def _load_pyproject(path: Path) -> dict:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _source_version(path: Path) -> str | None:
    match = re.search(r'__version__\s*=\s*"([^"]+)"', path.read_text(encoding="utf-8"))
    return match.group(1) if match else None


def _source_file(package_dir: Path, package_name: str) -> Path:
    module = package_name.replace("-", "_")
    return package_dir / "src" / module / "__init__.py"


def main() -> int:
    errors: list[str] = []
    versions: dict[str, str] = {}
    for name, package_dir in PACKAGES.items():
        pyproject_path = package_dir / "pyproject.toml"
        if not pyproject_path.exists():
            errors.append(f"{name}: missing pyproject.toml")
            continue
        data = _load_pyproject(pyproject_path)
        project = data.get("project", {})
        version = str(project.get("version", ""))
        versions[name] = version
        if project.get("name") != name:
            errors.append(f"{name}: project.name is {project.get('name')!r}")
        if not version:
            errors.append(f"{name}: missing project.version")
        source_version = _source_version(_source_file(package_dir, name))
        if source_version != version:
            errors.append(f"{name}: __version__={source_version!r} != pyproject {version!r}")
        readme = package_dir / str(project.get("readme", "README.md"))
        if not readme.exists():
            errors.append(f"{name}: missing README {readme}")
        license_files = project.get("license-files", [])
        if not license_files or not any((package_dir / item).exists() for item in license_files):
            errors.append(f"{name}: missing license file")
        if "dependencies" not in project:
            errors.append(f"{name}: missing project.dependencies")

    control = _load_pyproject(PACKAGES["harnessdeck-control"] / "pyproject.toml")
    control_deps = control.get("project", {}).get("dependencies", [])
    expected = f"harnessdeck>={versions.get('harnessdeck', '')},<0.2.0"
    if expected not in control_deps:
        errors.append(f"harnessdeck-control: dependency {expected!r} not in {control_deps!r}")

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(
        "Release metadata OK: "
        + ", ".join(f"{name}=={version}" for name, version in sorted(versions.items()))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
