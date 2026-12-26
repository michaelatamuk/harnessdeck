"""Shared scenario helpers for Codex adapter integration tests."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext, HostTool, OutputChannel, OutputEvent, OutputOperation
from tests.integration.codex.conformance_profile import fake_python_env


def make_context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "codex-test",
        "workspace": ".",
        "instructions": "You are a test agent for HarnessDeck.",
    }
    values.update(overrides)
    return HarnessContext(**values)


def add_tool() -> HostTool:
    return HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
        handler=lambda a, b: a + b,
    )


def codex_config(state_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "codex_bin": "codex-fake",
        "model": "codex-mini",
        "approval_policy": "never",
        "request_timeout_s": 10.0,
        "close_timeout_s": 2.0,
        "env": fake_python_env(state_path),
    }
    config.update(overrides)
    return config


def read_fake_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {}
    last_error: Exception | None = None
    for _attempt in range(50):
        try:
            text = state_path.read_text(encoding="utf-8")
            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError) as exc:
            # The fake app-server replaces its state file after each request;
            # on Windows an in-flight replace can briefly deny a concurrent read.
            last_error = exc
            time.sleep(0.02)
    raise AssertionError(f"could not read fake Codex state file: {last_error}")


def requests_for(state: dict[str, Any], method: str) -> list[dict[str, Any]]:
    return [
        item
        for item in state.get("requests", [])
        if isinstance(item, dict) and item.get("method") == method
    ]


def response_for(state: dict[str, Any], method: str) -> list[dict[str, Any]]:
    return [
        item
        for item in state.get("client_responses", [])
        if isinstance(item, dict) and item.get("method") == method
    ]


async def wait_for_answer_delta(events: Sequence[Any], *, timeout: float = 10.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if any(
            isinstance(envelope.payload, OutputEvent)
            and envelope.payload.channel is OutputChannel.ANSWER
            and envelope.payload.operation is OutputOperation.DELTA
            for envelope in events
        ):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for the first streamed answer delta")


__all__ = [
    "add_tool",
    "codex_config",
    "make_context",
    "read_fake_state",
    "requests_for",
    "response_for",
    "wait_for_answer_delta",
]
