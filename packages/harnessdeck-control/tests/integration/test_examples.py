"""Smoke tests for the runnable HarnessDeck Control examples."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = PACKAGE_ROOT / "examples"


def _run_example(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(EXAMPLES / script), *args],
        cwd=str(PACKAGE_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def test_quickstart_example(tmp_path: Path) -> None:
    result = _run_example("quickstart.py", "--db", str(tmp_path / "quick.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Echo: hello control" in result.stdout
    assert "[task.completed] Task completed" in result.stdout


def test_checkpoint_resume_example(tmp_path: Path) -> None:
    result = _run_example("checkpoint_resume.py", "--db", str(tmp_path / "checkpoint.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Stored: cobalt" in result.stdout
    assert "Memory: cobalt" in result.stdout
    assert "checkpoint saved: True" in result.stdout


def test_approvals_example(tmp_path: Path) -> None:
    result = _run_example("approvals.py", "--db", str(tmp_path / "approvals.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "staging: approval approved" in result.stdout
    assert "production: approval denied" in result.stdout
    assert "Tool deploy completed" in result.stdout
    assert "Tool denied: deploy" in result.stdout


def test_automations_example(tmp_path: Path) -> None:
    result = _run_example("automations.py", "--db", str(tmp_path / "automations.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "schedule task: completed" in result.stdout
    assert "webhook task: completed" in result.stdout
    assert "TCK-1042" in result.stdout


def test_skills_mcp_example(tmp_path: Path) -> None:
    result = _run_example("skills_mcp.py", "--db", str(tmp_path / "options.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Echo: hello with options" in result.stdout
    assert "skills: ['brief-answers']" in result.stdout
    assert "mcp:    ['local-add']" in result.stdout


def test_durability_example(tmp_path: Path) -> None:
    result = _run_example("durability.py", "--db", str(tmp_path / "durability.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "idempotent replay: True" in result.stdout
    assert "delivery acknowledged: delivered" in result.stdout
    assert "metrics: tasks=1" in result.stdout


def test_owner_scoping_example(tmp_path: Path) -> None:
    result = _run_example("owner_scoping.py", "--db", str(tmp_path / "owner.db"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "alice sees: ['hello alice']" in result.stdout
    assert "bob sees:   ['hello bob']" in result.stdout
    assert "isolated: True" in result.stdout


def test_dashboard_demo_seed_only(tmp_path: Path) -> None:
    result = _run_example(
        "dashboard_demo.py",
        "--seed-only",
        "--reset",
        "--db",
        str(tmp_path / "demo.db"),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Seeded demo tasks" in result.stdout
