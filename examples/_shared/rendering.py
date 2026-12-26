"""Uniform streaming/output rendering shared by every example."""

from __future__ import annotations

from harnessdeck import (
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    RuntimeSession,
    SendReceipt,
    ToolEvent,
    TurnLifecycle,
    TurnResult,
)


def _print_tool_event(payload: ToolEvent) -> None:
    if payload.phase is LifecyclePhase.STARTED:
        print(f"\n  [tool started] {payload.name} {dict(payload.arguments or {})}")
    elif payload.phase is LifecyclePhase.COMPLETED:
        print(f"  [tool completed] {payload.name}: {payload.result!r}")
    elif payload.phase is LifecyclePhase.FAILED:
        print(f"  [tool failed] {payload.name}: {payload.error}")


async def stream_receipt(session: RuntimeSession, receipt: SendReceipt) -> TurnResult | None:
    """Print a compact transcript for an already-sent turn and return its result."""

    answer_started = False
    result: TurnResult | None = None
    async for envelope in session.turn_events(receipt.turn_id):
        payload = envelope.payload
        if isinstance(payload, OutputEvent):
            if payload.channel is OutputChannel.ANSWER and payload.operation is OutputOperation.DELTA:
                if not answer_started:
                    print("assistant> ", end="", flush=True)
                    answer_started = True
                print(payload.content, end="", flush=True)
        elif isinstance(payload, ToolEvent):
            _print_tool_event(payload)
        elif isinstance(payload, TurnLifecycle) and payload.result is not None:
            result = payload.result
            if not answer_started and result.final_text:
                print(f"assistant> {result.final_text}", end="")
            print()
            print(
                f"  [{payload.phase.value}] usage={result.usage.total_tokens} tokens "
                f"duration={result.duration_ms} ms"
            )
            if result.error is not None:
                print(f"  error: {result.error.code}: {result.error.message}")
    print()
    return result


async def stream_and_print(session: RuntimeSession, prompt: str) -> TurnResult | None:
    """Send one prompt, print a compact turn transcript, and return its result."""

    receipt = await session.send(prompt)
    print(f"user> {prompt}")
    return await stream_receipt(session, receipt)


__all__ = ["stream_and_print", "stream_receipt"]
