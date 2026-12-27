"""``hd`` / ``hdeck`` command-line entry point."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from typing import TextIO

from .. import __version__
from ..core.errors import HarnessDeckError
from ..core.events import (
    DiagnosticEvent,
    EventEnvelope,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    ToolEvent,
    TurnLifecycle,
    TurnPhase,
    event_to_dict,
)
from ..core.models import HarnessInfo
from ..runtime import Runtime


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hd",
        description="HarnessDeck - one control deck for every agent harness.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("harnesses", help="list available harnesses")

    capabilities = subparsers.add_parser("capabilities", help="show capabilities of one or all harnesses")
    capabilities.add_argument("harness", nargs="?", help="harness name; omit to show all")

    run = subparsers.add_parser("run", help="run one turn with a harness")
    run.add_argument("--harness", default="mock", help="harness name (default: mock)")
    run.add_argument("--workspace", default=None, help="workspace directory exposed to the harness")
    run.add_argument("--agent-name", default="agent", help="logical agent name")
    run.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="emit newline-delimited JSON event envelopes instead of human output",
    )
    run.add_argument("--approve-tools", action="store_true", help="auto-approve tool requests")
    run.add_argument("prompt", nargs="+", help="input text")
    return parser


def _cmd_harnesses(runtime: Runtime) -> int:
    infos = runtime.infos()
    if not infos:
        print("no harnesses registered")
        return 0
    width = max(len(name) for name in infos)
    print(f"{'HARNESS'.ljust(width)}  {'VERSION':<8}  CAPABILITIES  DESCRIPTION")
    for name, info in infos.items():
        print(f"{name.ljust(width)}  {info.version:<8}  {len(info.capabilities):<12}  {info.description}")
    return 0


def _print_info(info: HarnessInfo, *, out: TextIO | None = None) -> None:
    stream = out or sys.stdout
    print(f"{info.name} {info.version}", file=stream)
    if info.description:
        print(f"  {info.description}", file=stream)
    print(f"  protocol: {info.protocol_version}", file=stream)
    capability_names = ", ".join(sorted(item.value for item in info.capabilities)) or "none"
    print(f"  capabilities: {capability_names}", file=stream)
    print(
        "  host required: "
        + (", ".join(sorted(item.value for item in info.required_host_capabilities)) or "none"),
        file=stream,
    )
    print(
        "  host optional: "
        + (", ".join(sorted(item.value for item in info.optional_host_capabilities)) or "none"),
        file=stream,
    )


def _cmd_capabilities(runtime: Runtime, harness: str | None) -> int:
    if harness is not None:
        _print_info(runtime.info(harness))
        return 0
    for info in runtime.infos().values():
        _print_info(info)
    return 0


async def _cmd_run(runtime: Runtime, args: argparse.Namespace) -> int:
    from ..core.interactions import allow_all

    prompt = " ".join(args.prompt).strip()
    if not prompt:
        print("error: prompt must not be empty", file=sys.stderr)
        return 2

    approvals = allow_all if args.approve_tools else None
    async with await runtime.open(
        args.harness,
        agent_name=args.agent_name,
        workspace=args.workspace,
        approvals=approvals,
    ) as session:
        receipt = await session.send(prompt)
        streamed_answer = False
        final_seen = False
        exit_code = 0

        async for envelope in session.turn_events(receipt.turn_id):
            payload = envelope.payload
            if args.json_output:
                print(json.dumps(event_to_dict(envelope), ensure_ascii=False))
            else:
                streamed_answer = _render_human(envelope, streamed_answer=streamed_answer)

            if isinstance(payload, TurnLifecycle):
                if payload.phase is TurnPhase.FINISHED:
                    final_seen = True
                    if not args.json_output:
                        if streamed_answer:
                            print()
                        elif payload.result is not None and payload.result.final_text:
                            print(payload.result.final_text)
                elif payload.phase is TurnPhase.ABORTED:
                    final_seen = True
                    exit_code = 130
                    if not args.json_output:
                        if streamed_answer:
                            print()
                        print("[aborted]", file=sys.stderr)
                elif payload.phase is TurnPhase.FAILED:
                    final_seen = True
                    exit_code = 1
                    if not args.json_output:
                        if streamed_answer:
                            print()
                        message = (
                            payload.result.error.message
                            if payload.result is not None and payload.result.error is not None
                            else "turn failed"
                        )
                        print(f"[failed] {message}", file=sys.stderr)
        if not final_seen:
            print("error: turn stream ended without a terminal event", file=sys.stderr)
            return 1
        return exit_code


def _render_human(envelope: EventEnvelope, *, streamed_answer: bool) -> bool:
    """Render one non-terminal event; return whether answer text was streamed."""

    payload = envelope.payload
    if isinstance(payload, OutputEvent):
        if payload.channel is OutputChannel.ANSWER and payload.operation is OutputOperation.DELTA:
            content = payload.content
            if isinstance(content, str):
                print(content, end="", flush=True)
            elif content is not None:
                print(json.dumps(content, ensure_ascii=False), end="", flush=True)
            return True
    elif isinstance(payload, ToolEvent):
        if payload.phase.value == "started":
            print(f"\n[tool:start] {payload.name}", file=sys.stderr)
        elif payload.phase.value == "completed":
            print(f"[tool:done] {payload.name}", file=sys.stderr)
        elif payload.phase.value == "failed":
            print(f"[tool:failed] {payload.name}: {payload.error or ''}", file=sys.stderr)
    elif isinstance(payload, DiagnosticEvent):
        print(f"[{payload.level}] {payload.message}", file=sys.stderr)
    return streamed_answer


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    runtime = Runtime()
    try:
        if args.command == "harnesses":
            return _cmd_harnesses(runtime)
        if args.command == "capabilities":
            return _cmd_capabilities(runtime, args.harness)
        if args.command == "run":
            return asyncio.run(_cmd_run(runtime, args))
    except HarnessDeckError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    parser.error(f"unknown command {args.command!r}")
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
