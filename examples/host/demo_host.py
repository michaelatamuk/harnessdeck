"""End-to-end example host: approvals, a checkpoint saved to disk, and resume.

Runs offline with the built-in mock harness. With a configured adapter that
advertises HOST_TOOLS and CHECKPOINT (for example openJiuwen, Claude, or Codex),
the same host code runs the release-assistant scenario with that real harness.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _shared import add_harness_argument, load_scenario, make_deploy_tool, stream_and_print

from harnessdeck import (
    ApprovalRequest,
    ApprovalResponse,
    Capability,
    Checkpoint,
    ResumePolicy,
    Runtime,
)

INSTRUCTIONS = (
    "You are a release assistant. You MUST call the deploy tool for every deployment request; "
    "never answer without calling it. If a deployment is denied, report the denial briefly."
)


def checkpoint_path(state_dir: Path) -> Path:
    return state_dir / "host-checkpoint.json"


def save_checkpoint(path: Path, checkpoint: Checkpoint) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(asdict(checkpoint), indent=2, sort_keys=True), encoding="utf-8")
    temp.replace(path)


def load_checkpoint(path: Path) -> Checkpoint:
    return Checkpoint(**json.loads(path.read_text(encoding="utf-8")))


async def approve(request: ApprovalRequest) -> ApprovalResponse:
    target = str(request.arguments.get("target", "unknown"))
    approved = target != "production"
    reason = "staging targets are allowed" if approved else "production changes need a human"
    print(f"  [approval] {request.tool_name} target={target!r} -> {'allow' if approved else 'deny'}")
    return ApprovalResponse(request_id=request.request_id, approved=approved, reason=reason)


def prompts_for(harness: str) -> tuple[str, str, str, str]:
    if harness == "mock":
        return (
            'tool:deploy {"approval": true, "target": "staging"}',
            'tool:deploy {"approval": true, "target": "production"}',
            "remember staging=approved; production=denied",
            "recall",
        )
    return (
        "Use the deploy tool to deploy the current build to staging.",
        "Use the deploy tool to deploy the current build to production.",
        "Remember this exact release-gate status: staging=approved; production=denied. Reply OK only.",
        "What is the release-gate status? Reply with the exact status only.",
    )


async def run_demo(args: argparse.Namespace, runtime: Runtime) -> int:
    harness = args.harness
    info = runtime.info(harness)
    required = (Capability.HOST_TOOLS, Capability.CHECKPOINT)
    missing = [capability.value for capability in required if not info.supports(capability)]
    if missing:
        print(
            f"{harness!r} does not advertise {', '.join(missing)}. This host demo needs portable "
            "host tools and checkpoints; try --harness mock or --harness openjiuwen.",
            file=sys.stderr,
        )
        return 2

    state_dir = Path(args.state_dir).expanduser().resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    saved_path = checkpoint_path(state_dir)
    if args.reset:
        for name in (
            "host-checkpoint.json",
            "host-checkpoint.tmp",
            "checkpoints.db",
            "checkpoints.db-wal",
            "checkpoints.db-shm",
        ):
            candidate = state_dir / name
            if candidate.exists():
                candidate.unlink()
    elif saved_path.exists():
        saved_path.unlink()

    scenario = load_scenario(runtime, harness, "checkpoint", temp_dir=state_dir)
    open_kwargs: dict[str, Any] = dict(scenario.open_kwargs)
    config: dict[str, Any] = dict(open_kwargs.get("config") or {})
    if harness != "mock":
        config["require_tool_approval"] = True
        open_kwargs["config"] = config
    open_kwargs["instructions"] = INSTRUCTIONS
    open_kwargs["tools"] = [make_deploy_tool()]
    open_kwargs["approvals"] = approve

    deploy_staging, deploy_production, remember, recall = prompts_for(harness)
    print(f"harness: {harness}\nstate:   {state_dir}")

    print("\n== first harness cycle ==")
    native_before: str | None
    async with await runtime.open(
        harness, agent_name="release-assistant", workspace=".", **open_kwargs
    ) as first:
        for prompt in (deploy_staging, deploy_production, remember):
            await stream_and_print(first, prompt)
        checkpoint = await first.export_checkpoint()
        if checkpoint is None:
            print("harness did not export a checkpoint", file=sys.stderr)
            return 1
        save_checkpoint(saved_path, checkpoint)
        native_before = first.native_session_id
        print(f"\ncheckpoint saved: {saved_path}")
        print(f"native session:   {native_before}")

    saved = load_checkpoint(saved_path)
    print("\n== new harness cycle (checkpoint loaded from disk) ==")
    resume_kwargs = dict(open_kwargs)
    resume_kwargs["checkpoint"] = saved
    resume_kwargs["resume_policy"] = ResumePolicy.REQUIRE
    async with await runtime.open(
        harness, agent_name="release-assistant", workspace=".", **resume_kwargs
    ) as resumed:
        await stream_and_print(resumed, recall)
        native_after = resumed.native_session_id
        print(f"\nresumed native session: {native_after}")
        if native_before is not None and native_after != native_before:
            print("resume did not restore the same native session id", file=sys.stderr)
            return 1

    print("host demo complete: approvals enforced, checkpoint loaded from disk, session resumed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    runtime = Runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    add_harness_argument(parser, runtime.harnesses())
    parser.add_argument(
        "--state-dir",
        default=".harnessdeck/demo-host",
        help="directory for the host checkpoint and adapter state (default: .harnessdeck/demo-host)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="clear this demo's checkpoint files in the state directory before running",
    )
    args = parser.parse_args(argv)
    return asyncio.run(run_demo(args, runtime))


if __name__ == "__main__":
    raise SystemExit(main())
