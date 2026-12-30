"""Opt-in live tests for the openJiuwen PersistentAgent adapter.

They run only when OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and
OPENJIUWEN_API_BASE are supplied. No credentials are stored in the repository.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    HarnessContext,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    ResumePolicy,
    ToolEvent,
    TurnPhase,
    UserInputRequest,
    UserInputResponse,
)
from harnessdeck.harnesses.openjiuwen_persistent import OpenJiuwenPersistentAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of

_LIVE_API_KEY = os.getenv("OPENJIUWEN_API_KEY")
_LIVE_API_BASE = os.getenv("OPENJIUWEN_API_BASE")
_LIVE_MODEL = os.getenv("OPENJIUWEN_MODEL_NAME")

if not (_LIVE_API_KEY and _LIVE_API_BASE and _LIVE_MODEL):
    pytest.skip(
        "set OPENJIUWEN_MODEL_NAME, OPENJIUWEN_API_KEY and OPENJIUWEN_API_BASE to run live tests",
        allow_module_level=True,
    )

pytestmark = pytest.mark.asyncio(loop_scope="module")
CONTRACT_TIMEOUT_S = 180.0


def _live_config(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": _LIVE_MODEL,
        "model_provider": os.getenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI"),
        "api_key": _LIVE_API_KEY,
        "api_base": _LIVE_API_BASE,
        "verify_ssl": True,
        "max_iterations": 5,
        "persistent_db_path": str(tmp_path / "persistent-live.db"),
    }
    config.update(overrides)
    return config


def _live_context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_id": "openjiuwen-persistent-live",
        "host_session_id": "openjiuwen-persistent-live-host",
        "agent_name": "openjiuwen-persistent-live-test",
        "workspace": ".",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def test_persistent_live_plain_turn_and_session_memory(tmp_path: Path) -> None:
    system_prompt = (
        "You are a memory test assistant. Remember codewords exactly and repeat them when asked."
    )
    harness = OpenJiuwenPersistentAdapter().create(
        _live_config(tmp_path, system_prompt=system_prompt)
    )
    await harness.start(_live_context(instructions=system_prompt))
    try:
        first = await harness.send(
            HarnessInput("Remember this codeword exactly: COBALT-731. Reply with OK only.")
        )
        first_events = await collect_turn(harness, first.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(first_events, first.turn_id)
        first_terminal = terminal_of(first_events)
        assert first_terminal.phase is TurnPhase.FINISHED, first_terminal.result
        assert first_terminal.result is not None
        assert first_terminal.result.final_text is not None
        assert first_terminal.result.usage.total_tokens > 0

        second = await harness.send(
            HarnessInput("What is the codeword? Reply with the codeword only.")
        )
        second_events = await collect_turn(harness, second.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(second_events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "COBALT-731" in terminal.result.final_text
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


def _make_add_tool() -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="add",
        description="Add two numbers and return their sum.",
        input_params={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


async def test_persistent_live_tool_approval_allow_and_deny(tmp_path: Path) -> None:
    system_prompt = (
        "You are a precise arithmetic assistant. You MUST call the provided add tool for "
        "every arithmetic question; never compute the sum yourself. When finished, reply "
        "with just the numeric result."
    )
    approved: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        approved.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="live ok")

    allowed = OpenJiuwenPersistentAdapter().create(
        _live_config(
            tmp_path,
            persistent_db_path=str(tmp_path / "approved.db"),
            system_prompt=system_prompt,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await allowed.start(_live_context(instructions=system_prompt, approvals=approve))
    try:
        receipt = await allowed.send(
            HarnessInput("Use the add tool to compute 17 + 25. Reply with just the number.")
        )
        events = await collect_turn(allowed, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "42" in terminal.result.final_text
        assert len(approved) == 1 and approved[0].tool_name == "add"
        completed = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, ToolEvent)
            and envelope.payload.phase is LifecyclePhase.COMPLETED
        ]
        assert any(tool.name == "add" for tool in completed)
    finally:
        await allowed.stop()

    denied: list[ApprovalRequest] = []

    async def deny(request: ApprovalRequest) -> ApprovalResponse:
        denied.append(request)
        return ApprovalResponse(
            request_id=request.request_id, approved=False, reason="live denied"
        )

    rejected = OpenJiuwenPersistentAdapter().create(
        _live_config(
            tmp_path,
            persistent_db_path=str(tmp_path / "denied.db"),
            system_prompt=system_prompt,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await rejected.start(_live_context(instructions=system_prompt, approvals=deny))
    try:
        receipt = await rejected.send(
            HarnessInput("Use the add tool to compute 17 + 25. Reply with just the number.")
        )
        events = await collect_turn(rejected, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert denied and denied[0].tool_name == "add"
        tools = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, ToolEvent)
        ]
        assert not any(tool.phase is LifecyclePhase.COMPLETED for tool in tools)
    finally:
        await rejected.stop()


async def test_persistent_live_approve_for_session(tmp_path: Path) -> None:
    system_prompt = (
        "You are a precise arithmetic assistant. You MUST call the provided add tool for "
        "every arithmetic question; never compute the sum yourself. When finished, reply "
        "with just the numeric result."
    )
    seen: list[ApprovalRequest] = []

    async def approve_for_session(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(
            request_id=request.request_id,
            approved=True,
            reason="remember for this session",
            remember=True,
        )

    harness = OpenJiuwenPersistentAdapter().create(
        _live_config(
            tmp_path,
            system_prompt=system_prompt,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await harness.start(_live_context(instructions=system_prompt, approvals=approve_for_session))
    try:
        first = await harness.send(
            HarnessInput("Use the add tool to compute 17 + 25. Reply with just the number.")
        )
        first_terminal = terminal_of(
            await collect_turn(harness, first.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert first_terminal.phase is TurnPhase.FINISHED, first_terminal.result
        assert first_terminal.result is not None and "42" in (
            first_terminal.result.final_text or ""
        )
        assert len(seen) == 1

        second = await harness.send(
            HarnessInput("Use the add tool to compute 3 + 4. Reply with just the number.")
        )
        second_terminal = terminal_of(
            await collect_turn(harness, second.turn_id, timeout=CONTRACT_TIMEOUT_S)
        )
        assert second_terminal.phase is TurnPhase.FINISHED, second_terminal.result
        assert second_terminal.result is not None and "7" in (
            second_terminal.result.final_text or ""
        )
        assert len(seen) == 1
    finally:
        await harness.stop()


async def test_persistent_live_ask_user_pause_and_resume(tmp_path: Path) -> None:
    seen: list[UserInputRequest] = []

    async def answer(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        answers: dict[str, str] = {}
        for question in request.questions:
            text = str(question.get("question", ""))
            if text:
                answers[text] = "Blue"
        return UserInputResponse(request_id=request.request_id, answers=answers)

    system_prompt = (
        "You are a test assistant. You MUST call the ask_user tool and ask which color "
        "the user prefers before answering. After the tool result, reply with just the "
        "chosen color."
    )
    harness = OpenJiuwenPersistentAdapter().create(
        _live_config(tmp_path, system_prompt=system_prompt)
    )
    await harness.start(_live_context(instructions=system_prompt, user_inputs=answer))
    try:
        receipt = await harness.send(
            HarnessInput("Ask me which color I prefer, then tell me my choice.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert seen, "ask_user pause was not routed to the host user input handler"
        assert terminal.result is not None and terminal.result.final_text is not None
        answer_text = terminal.result.final_text.lower()
        assert "blue" in answer_text or "\u84dd" in answer_text
    finally:
        await harness.stop()


async def test_persistent_live_workspace_read_and_write(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("LIVE-READ-918", encoding="utf-8")
    system_prompt = (
        "You are a workspace assistant. When asked to read or write a file, you MUST use "
        "the read_file or write_file tool with a workspace-relative path; never guess file "
        "contents and never claim success without using the tool."
    )
    harness = OpenJiuwenPersistentAdapter().create(
        _live_config(
            tmp_path,
            persistent_db_path=str(tmp_path / "workspace.db"),
            system_prompt=system_prompt,
            persistent_workspace_read=True,
            persistent_workspace_write=True,
        )
    )
    await harness.start(_live_context(instructions=system_prompt, workspace=str(workspace)))
    try:
        read_receipt = await harness.send(
            HarnessInput("Use read_file to read hello.txt and reply with its exact contents.")
        )
        read_events = await collect_turn(harness, read_receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        read_terminal = terminal_of(read_events)
        assert read_terminal.phase is TurnPhase.FINISHED, read_terminal.result
        assert read_terminal.result is not None and "LIVE-READ-918" in (
            read_terminal.result.final_text or ""
        )

        write_receipt = await harness.send(
            HarnessInput(
                "Use write_file to create written.txt with exactly LIVE-WRITE-427, then reply DONE."
            )
        )
        write_events = await collect_turn(harness, write_receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        write_terminal = terminal_of(write_events)
        assert write_terminal.phase is TurnPhase.FINISHED, write_terminal.result
        assert (workspace / "written.txt").is_file()
        assert "LIVE-WRITE-427" in (workspace / "written.txt").read_text(encoding="utf-8")
    finally:
        await harness.stop()


async def test_persistent_live_structured_output(tmp_path: Path) -> None:
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "integer"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    system_prompt = (
        "You are a structured-output test assistant. You MUST submit the answer by calling "
        "the structured_output tool with a JSON object matching its schema; do not answer "
        "in prose."
    )
    harness = OpenJiuwenPersistentAdapter().create(
        _live_config(tmp_path, system_prompt=system_prompt, output_schema=schema)
    )
    await harness.start(_live_context(instructions=system_prompt))
    try:
        receipt = await harness.send(
            HarnessInput(
                "Use the structured_output tool with {\"answer\": 42}. Then stop."
            )
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert dict(terminal.result.structured_output or {}) == {"answer": 42}
    finally:
        await harness.stop()


async def test_persistent_live_graceful_abort(tmp_path: Path) -> None:
    harness = OpenJiuwenPersistentAdapter().create(_live_config(tmp_path))
    await harness.start(_live_context())
    try:
        receipt = await harness.send(
            HarnessInput(
                "Write a very long detailed essay about the history of computing, at least "
                "3000 words, with one fact per line."
            )
        )
        first_chunk = asyncio.Event()

        async def collect_with_signal() -> list[Any]:
            chunks: list[Any] = []
            async for envelope in harness.turn_events(receipt.turn_id):
                chunks.append(envelope)
                payload = envelope.payload
                if (
                    isinstance(payload, OutputEvent)
                    and payload.channel is OutputChannel.ANSWER
                    and payload.operation is OutputOperation.DELTA
                ):
                    first_chunk.set()
            return chunks

        collecting = asyncio.create_task(collect_with_signal())
        await asyncio.wait_for(first_chunk.wait(), timeout=CONTRACT_TIMEOUT_S)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.ABORTED, terminal.result
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_persistent_live_checkpoint_resume_across_instances(tmp_path: Path) -> None:
    system_prompt = (
        "You are a memory test assistant. Remember codewords exactly and repeat them when asked."
    )
    config = _live_config(tmp_path, system_prompt=system_prompt)
    first = OpenJiuwenPersistentAdapter().create(config)
    await first.start(_live_context(instructions=system_prompt))
    try:
        receipt = await first.send(
            HarnessInput("Remember this codeword exactly: SILVER-482. Reply with OK only.")
        )
        first_events = await collect_turn(first, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        assert terminal_of(first_events).phase is TurnPhase.FINISHED, terminal_of(first_events).result
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
    finally:
        await first.stop()

    second = OpenJiuwenPersistentAdapter().create(config)
    await second.start(
        _live_context(
            instructions=system_prompt,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        receipt = await second.send(
            HarnessInput("What was the codeword? Reply with the codeword only.")
        )
        events = await collect_turn(second, receipt.turn_id, timeout=CONTRACT_TIMEOUT_S)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "SILVER-482" in terminal.result.final_text
    finally:
        await second.stop()
