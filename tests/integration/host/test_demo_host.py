"""End-to-end test of the mock run for the host app demo."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def test_demo_host_mock_enforces_approvals_and_resumes_checkpoint(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPO / "src"), env.get("PYTHONPATH", "")) if part
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO / "examples" / "host" / "demo_host.py"),
            "--harness",
            "mock",
            "--state-dir",
            str(state_dir),
            "--reset",
        ],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, output
    assert "[approval] deploy target='staging' -> allow" in output
    assert "[approval] deploy target='production' -> deny" in output
    assert "tool denied" in output.lower()
    assert "checkpoint saved" in output
    assert "resumed native session:" in output
    assert "Memory: staging=approved; production=denied" in output
    assert "host demo complete" in output

    saved = json.loads((state_dir / "host-checkpoint.json").read_text(encoding="utf-8"))
    assert saved["harness"] == "mock"
    assert str(saved["native_session_id"]).startswith("mock-")
    assert str(saved["native_session_id"]) in output.split("resumed native session:", 1)[1]
