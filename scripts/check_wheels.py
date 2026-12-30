"""Build Core and Control wheels and smoke-test them in a clean virtual environment.

This script never publishes anything and never reads credentials. It is intended for
CI and local pre-release checks:

1. Build both wheels into a temporary directory with pip.
2. Create a clean venv.
3. Install the Core wheel only (no extras, no Control), import Core, and run the
   ``hd`` CLI including the mock harness.
4. Install the Control wheel from the same local wheelhouse and verify `hd-control`,
   imports, and packaged web assets.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import tomllib
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = ROOT / "packages" / "harnessdeck"
CONTROL_DIR = ROOT / "packages" / "harnessdeck-control"


def _run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        command,
        cwd=str(cwd or ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        printable = " ".join(command)
        raise RuntimeError(
            f"command failed ({result.returncode}): {printable}\n"
            f"stdout:\n{result.stdout[-4000:]}\n"
            f"stderr:\n{result.stderr[-4000:]}"
        )
    return result.stdout


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _venv_script(venv_dir: Path, name: str) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / f"{name}.exe"
    return venv_dir / "bin" / name


def _package_version(package_dir: Path) -> str:
    with (package_dir / "pyproject.toml").open("rb") as handle:
        data = tomllib.load(handle)
    version = data.get("project", {}).get("version")
    if not isinstance(version, str) or not version:
        raise RuntimeError(f"missing project.version in {package_dir / 'pyproject.toml'}")
    return version


def _wheel(dist: Path, package: str) -> Path:
    matches = sorted(dist.glob(f"{package}-*.whl"))
    if len(matches) != 1:
        raise RuntimeError(f"expected one wheel for {package}, found {matches!r}")
    return matches[0]


def _build_wheels(dist: Path) -> tuple[Path, Path]:
    for package_dir in (CORE_DIR, CONTROL_DIR):
        _run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                str(package_dir),
                "--no-deps",
                "--disable-pip-version-check",
                "--wheel-dir",
                str(dist),
            ]
        )
    return _wheel(dist, "harnessdeck"), _wheel(dist, "harnessdeck_control")


def _create_clean_venv(venv_dir: Path) -> Path:
    builder = venv.EnvBuilder(with_pip=True, clear=True)
    builder.create(venv_dir)
    return _venv_python(venv_dir)


def _install_local(python: Path, dist: Path, requirement: str) -> None:
    _run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--no-index",
            "--find-links",
            str(dist),
            "--disable-pip-version-check",
            requirement,
        ]
    )


def _smoke_core(python: Path, venv_dir: Path) -> None:
    expected = _package_version(CORE_DIR)
    output = _run(
        [
            str(python),
            "-c",
            (
                "import importlib.util, pathlib, harnessdeck; "
                f"assert harnessdeck.__version__ == {expected!r}, harnessdeck.__version__; "
                "assert importlib.util.find_spec('harnessdeck_control') is None; "
                "assert pathlib.Path(harnessdeck.__file__).with_name('py.typed').is_file(); "
                "print('core-ok')"
            ),
        ]
    )
    if "core-ok" not in output:
        raise RuntimeError(f"unexpected Core import output: {output!r}")

    hd = _venv_script(venv_dir, "hd")
    version = _run([str(hd), "--version"])
    if expected not in version:
        raise RuntimeError(f"unexpected hd version output: {version!r}")
    harnesses = _run([str(hd), "harnesses"])
    for name in ("mock", "openjiuwen", "openjiuwen-persistent", "acp"):
        if name not in harnesses:
            raise RuntimeError(f"hd harnesses output missing {name!r}: {harnesses!r}")
    capabilities = _run([str(hd), "capabilities", "mock"])
    if "capabilities:" not in capabilities:
        raise RuntimeError(f"unexpected hd capabilities output: {capabilities!r}")
    smoke = _run([str(hd), "run", "--harness", "mock", "wheel smoke"])
    if not smoke.strip():
        raise RuntimeError("hd mock run produced no output")


def _smoke_control(python: Path, venv_dir: Path) -> None:
    expected = _package_version(CONTROL_DIR)
    output = _run(
        [
            str(python),
            "-c",
            (
                "import importlib.resources, harnessdeck_control; "
                f"assert harnessdeck_control.__version__ == {expected!r}, "
                "harnessdeck_control.__version__; "
                "assert importlib.resources.files('harnessdeck_control').joinpath("
                "'web/index.html').is_file(); "
                "print('control-ok')"
            ),
        ]
    )
    if "control-ok" not in output:
        raise RuntimeError(f"unexpected Control import output: {output!r}")

    hd_control = _venv_script(venv_dir, "hd-control")
    version = _run([str(hd_control), "--version"])
    if expected not in version:
        raise RuntimeError(f"unexpected hd-control version output: {version!r}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="harnessdeck-wheel-smoke-") as tmp:
        root = Path(tmp)
        dist = root / "dist"
        dist.mkdir()
        core_wheel, control_wheel = _build_wheels(dist)
        python = _create_clean_venv(root / "venv")
        _install_local(python, dist, str(core_wheel))
        _smoke_core(python, root / "venv")
        _install_local(python, dist, str(control_wheel))
        _smoke_control(python, root / "venv")
        print(
            "Clean-wheel smoke OK: "
            f"Core={core_wheel.name}, Control={control_wheel.name}"
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
