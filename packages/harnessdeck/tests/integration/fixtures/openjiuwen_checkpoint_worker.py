"""Subprocess worker for the cross-process openJiuwen checkpoint resume test."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from harnessdeck import Checkpoint, HarnessContext, HarnessInput, ResumePolicy
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter


def _serialize_checkpoint(checkpoint: Checkpoint) -> dict[str, Any]:
    return {
        "harness": checkpoint.harness,
        "harness_version": checkpoint.harness_version,
        "agent_id": checkpoint.agent_id,
        "host_session_id": checkpoint.host_session_id,
        "native_session_id": checkpoint.native_session_id,
        "sequence": checkpoint.sequence,
        "schema_version": checkpoint.schema_version,
        "data": dict(checkpoint.data),
        "created_at": checkpoint.created_at,
    }


def _deserialize_checkpoint(raw: dict[str, Any]) -> Checkpoint:
    return Checkpoint(
        harness=raw["harness"],
        harness_version=raw["harness_version"],
        agent_id=raw["agent_id"],
        host_session_id=raw["host_session_id"],
        native_session_id=raw["native_session_id"],
        sequence=raw["sequence"],
        schema_version=raw.get("schema_version", "1"),
        data=raw.get("data", {}),
        created_at=raw.get("created_at", 0.0),
    )


async def _run(args: argparse.Namespace) -> None:
    config = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": args.api_base,
        "verify_ssl": False,
        "max_iterations": 4,
        "checkpoint_db_path": args.db,
        "console_logs": False,
    }
    checkpoint = None
    context_kwargs: dict[str, Any] = {
        "agent_id": "xproc-agent",
        "host_session_id": "xproc-host",
        "workspace": ".",
        "instructions": "You are a cross-process resume test agent.",
    }
    if args.mode == "resume":
        checkpoint = _deserialize_checkpoint(json.loads(Path(args.checkpoint_in).read_text(encoding="utf-8")))
        context_kwargs["checkpoint"] = checkpoint
        context_kwargs["resume_policy"] = ResumePolicy.REQUIRE

    harness = OpenJiuwenAdapter().create(config)
    await harness.start(HarnessContext(**context_kwargs))
    try:
        receipt = await harness.send(HarnessInput(args.prompt))
        result = None
        async for envelope in harness.turn_events(receipt.turn_id):
            result = getattr(envelope.payload, "result", None)
            if result is not None:
                break
        if result is None or result.status.value != "completed":
            raise SystemExit(f"turn did not complete: {result!r}")
        print(result.final_text or "")
        if args.mode == "create":
            exported = await harness.export_checkpoint()
            if exported is None:
                raise SystemExit("no checkpoint exported")
            Path(args.checkpoint_out).write_text(
                json.dumps(_serialize_checkpoint(exported), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        Path(args.result_out).write_text(result.final_text or "", encoding="utf-8")
    finally:
        await harness.stop()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("create", "resume"), required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--api-base", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--checkpoint-out", default="")
    parser.add_argument("--checkpoint-in", default="")
    parser.add_argument("--result-out", required=True)
    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
