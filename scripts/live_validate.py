"""Run opt-in Claude and/or Codex live tests and save a shareable result bundle.

The script never asks for, reads, or writes credentials. Authenticate Claude Code
and/or Codex first using their native flows or environment variables. Results are
written under ``validation-results/<timestamp>/`` by default (gitignored).
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
SUITES: dict[str, dict[str, Any]] = {
    "claude": {
        "gate": "HARNESSDECK_CLAUDE_LIVE",
        "tests": (
            "tests/integration/claude/test_claude_live.py",
            "tests/integration/claude/test_claude_live_controls.py",
        ),
        "expected_tests": 5,
    },
    "codex": {
        "gate": "HARNESSDECK_CODEX_LIVE",
        "tests": (
            "tests/integration/codex/test_codex_live.py",
            "tests/integration/codex/test_codex_live_controls.py",
        ),
        "expected_tests": 6,
    },
}
_SECRET_ENV_NAMES = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY")


def _redact(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "[REDACTED_KEY]", text)
    return re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{8,}", r"\1[REDACTED]", text)


def _command_output(command: list[str], *, timeout: float = 15.0) -> str | None:
    try:
        completed = subprocess.run(
            command,
            cwd=str(REPO),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    output = (completed.stdout or completed.stderr).strip()
    return output or None


def _codex_bin() -> str | None:
    override = os.getenv("HARNESSDECK_CODEX_BIN", "").strip()
    if override:
        return override
    return shutil.which("codex")


def _claude_sdk_version() -> str | None:
    try:
        return importlib.metadata.version("claude-agent-sdk")
    except importlib.metadata.PackageNotFoundError:
        return None


def _codex_version(binary: str | None) -> str | None:
    if not binary:
        return None
    output = _command_output([binary, "--version"])
    if output is None:
        return None
    first_line = output.splitlines()[0].strip()
    return first_line[:120] or None


def _environment() -> dict[str, Any]:
    codex_binary = _codex_bin()
    claude_sdk_installed = importlib.util.find_spec("claude_agent_sdk") is not None
    return {
        "timestamp_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_commit": _command_output(["git", "rev-parse", "HEAD"]),
        "git_dirty": bool(_command_output(["git", "status", "--porcelain"])),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "claude": {
            "sdk_installed": claude_sdk_installed,
            "sdk_version": _claude_sdk_version(),
            "anthropic_api_key_env_present": bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
            "live_model": os.getenv("CLAUDE_LIVE_MODEL", "").strip() or None,
        },
        "codex": {
            "cli_found": bool(codex_binary),
            "cli_version": _codex_version(codex_binary),
            "bin_env_override_present": bool(os.getenv("HARNESSDECK_CODEX_BIN", "").strip()),
            "live_home_env_override_present": bool(
                os.getenv("HARNESSDECK_CODEX_LIVE_HOME", "").strip()
            ),
            "live_model": os.getenv("HARNESSDECK_CODEX_LIVE_MODEL", "").strip() or None,
        },
    }


def _preflight(harness: str, environment: dict[str, Any]) -> str | None:
    if harness == "claude":
        if not environment["claude"]["sdk_installed"]:
            return (
                "claude-agent-sdk is not installed; run: "
                'python -m pip install -e ".[claude]"'
            )
        return None
    if harness == "codex":
        if not environment["codex"]["cli_found"]:
            return (
                "Codex CLI was not found; put codex on PATH or set "
                "HARNESSDECK_CODEX_BIN"
            )
        return None
    return f"unknown harness {harness!r}"


def _parse_counts(output: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for line in reversed(output.splitlines()):
        matches = re.findall(r"(\d+) (passed|failed|skipped|errors?)\b", line)
        if not matches:
            continue
        for raw_count, raw_kind in matches:
            kind = "error" if raw_kind.startswith("error") else raw_kind
            counts[kind] = counts.get(kind, 0) + int(raw_count)
        break
    return counts


def _suite_summary(
    harness: str,
    *,
    result: str,
    exit_code: int | None,
    duration_s: float,
    counts: dict[str, int],
    log_file: str,
    notes: str | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "harness": harness,
        "result": result,
        "exit_code": exit_code,
        "duration_s": round(duration_s, 2),
        "counts": counts,
        "expected_tests": SUITES[harness]["expected_tests"],
        "gate_env": SUITES[harness]["gate"],
        "log_file": log_file,
    }
    if notes:
        summary["notes"] = notes
    return summary


def run_suite(
    harness: str,
    results_dir: Path,
    timeout_s: int,
    environment: dict[str, Any],
    secrets: list[str],
) -> dict[str, Any]:
    suite = SUITES[harness]
    log_file = f"{harness}.log"
    log_path = results_dir / log_file
    problem = _preflight(harness, environment)
    if problem is not None:
        message = f"PREFLIGHT FAILED: {problem}\n"
        log_path.write_text(message, encoding="utf-8")
        print(f"\n== {harness} live suite ==\n{message.strip()}")
        return _suite_summary(
            harness,
            result="failed",
            exit_code=None,
            duration_s=0.0,
            counts={},
            log_file=log_file,
            notes=problem,
        )

    env = os.environ.copy()
    env[suite["gate"]] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "no:logging",
        "-v",
        "--tb=short",
        *suite["tests"],
    ]
    print(f"\n== {harness} live suite ==\n$ python -m pytest -p no:logging -v --tb=short ...")
    started = time.monotonic()
    notes: str | None = None
    try:
        completed = subprocess.run(
            command,
            cwd=str(REPO),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        raw_output = completed.stdout or ""
        exit_code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout or ""
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", "replace")
        raw_output = f"{partial}\nTIMEOUT after {timeout_s}s\n"
        exit_code = 124
        notes = f"suite timed out after {timeout_s}s"
    except OSError as exc:
        raw_output = f"FAILED TO START: {type(exc).__name__}: {exc}\n"
        exit_code = 127
        notes = "failed to start pytest"
    duration_s = time.monotonic() - started
    output = _redact(raw_output, secrets)
    print(output)
    log_path.write_text(output, encoding="utf-8")
    counts = _parse_counts(output)
    passed = counts.get("passed", 0)
    failed = counts.get("failed", 0)
    skipped = counts.get("skipped", 0)
    errors = counts.get("error", 0)
    if exit_code == 0 and passed > 0 and failed == 0 and skipped == 0 and errors == 0:
        result = "passed"
    else:
        result = "failed"
        if exit_code == 0 and passed == 0:
            notes = notes or "pytest exited 0 but no tests ran (skipped or missing dependency)"
        elif skipped > 0:
            notes = notes or f"{skipped} test(s) were skipped; this suite is not fully validated"
    expected = int(suite["expected_tests"])
    if result == "passed" and passed != expected:
        result = "failed"
        notes = f"expected {expected} passed tests, got {passed}"
    return _suite_summary(
        harness,
        result=result,
        exit_code=exit_code,
        duration_s=duration_s,
        counts=counts,
        log_file=log_file,
        notes=notes,
    )


def _report_text(summary: dict[str, Any]) -> str:
    lines = [
        "HarnessDeck live validation",
        f"Overall: {str(summary['overall']).upper()}",
        f"Started (UTC): {summary['environment']['timestamp_utc']}",
        f"Git commit: {summary['environment'].get('git_commit') or 'unknown'}",
        f"Git dirty: {summary['environment'].get('git_dirty')}",
        f"Python: {summary['environment']['python']} on {summary['environment']['platform']}",
        "",
        "Suites:",
    ]
    for suite in summary["suites"]:
        counts = ", ".join(f"{key}={value}" for key, value in sorted(suite["counts"].items()))
        lines.append(
            f"- {suite['harness']}: {suite['result']} (exit_code={suite['exit_code']}, "
            f"duration={suite['duration_s']}s, {counts or 'no pytest counts'})"
        )
        if suite.get("notes"):
            lines.append(f"  note: {suite['notes']}")
        lines.append(f"  log: {suite['log_file']}")
    lines.extend(
        [
            "",
            "Send this whole folder back for validation. Credentials are not collected by",
            "this script; logs are redacted for common key and Bearer-token patterns.",
            "",
        ]
    )
    return "\n".join(lines)


def _dry_run(harnesses: list[str], environment: dict[str, Any]) -> int:
    print(json.dumps(environment, indent=2))
    for harness in harnesses:
        suite = SUITES[harness]
        problem = _preflight(harness, environment)
        print(f"\n[{harness}]")
        if problem:
            print(f"  preflight: FAILED - {problem}")
            continue
        print(f"  gate env: {suite['gate']}=1 (set automatically)")
        print(f"  command:  python -m pytest -p no:logging -v --tb=short {' '.join(suite['tests'])}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--harness",
        choices=("claude", "codex", "all"),
        default="all",
        help="which live suite(s) to run (default: all)",
    )
    parser.add_argument(
        "--results-dir",
        help="directory for logs and summary (default: validation-results/<UTC timestamp>)",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=1200,
        help="timeout per harness suite (default: 1200)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print preflight and commands without running tests",
    )
    args = parser.parse_args(argv)
    harnesses = ["claude", "codex"] if args.harness == "all" else [args.harness]
    environment = _environment()
    if args.dry_run:
        return _dry_run(harnesses, environment)

    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%d-%H%M%S")
    results_dir = (
        Path(args.results_dir).expanduser().resolve()
        if args.results_dir
        else REPO / "validation-results" / stamp
    )
    results_dir.mkdir(parents=True, exist_ok=True)
    secrets = [os.environ[name] for name in _SECRET_ENV_NAMES if os.environ.get(name)]
    print(f"Results directory: {results_dir}")
    print("Credentials are not collected; authenticate Claude Code and Codex natively first.")

    suites = [
        run_suite(harness, results_dir, args.timeout_seconds, environment, secrets)
        for harness in harnesses
    ]
    overall = "passed" if all(suite["result"] == "passed" for suite in suites) else "failed"
    summary = {"overall": overall, "environment": environment, "suites": suites}
    (results_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report = _report_text(summary)
    (results_dir / "report.txt").write_text(report, encoding="utf-8")
    print(f"\n== summary ==\n{report}")
    print(f"Saved result bundle to: {results_dir}")
    print("Send back the whole folder (for example as a zip). Logs are already redacted.")
    return 0 if overall == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
