"""Integration tests for the openJiuwen PersistentAgent adapter over a fake model server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

import asyncio
import sys

from harnessdeck.core import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    ConfigurationError,
    HarnessContext,
    HarnessInput,
    HarnessState,
    LifecyclePhase,
    ModelSelection,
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
from tests.integration.fixtures.fake_openai import FakeOpenAIServer


@pytest.fixture
def fake_openai():
    with FakeOpenAIServer() as server:
        yield server


def _config(server: FakeOpenAIServer, tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": server.base_url,
        "verify_ssl": False,
        "max_iterations": 4,
        "persistent_db_path": str(tmp_path / "persistent.db"),
    }
    config.update(overrides)
    return config


def _context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_id": "persistent-test-agent",
        "host_session_id": "persistent-test-host",
        "workspace": ".",
        "instructions": "You are a test agent for HarnessDeck PersistentAgent.",
    }
    values.update(overrides)
    return HarnessContext(**values)


async def test_persistent_plain_turn_multi_turn_and_checkpoint_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    config = _config(fake_openai, tmp_path)
    first = OpenJiuwenPersistentAdapter().create(config)
    await first.start(_context())
    try:
        receipt = await first.send(HarnessInput("hello conformance"))
        events = await collect_turn(first, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert terminal.result.metadata["harness"] == "openjiuwen-persistent"
        assert terminal.result.usage.total_tokens == 8

        second = await first.send(HarnessInput("second question unique-pa"))
        second_events = await collect_turn(first, second.turn_id, timeout=40)
        assert terminal_of(second_events).phase is TurnPhase.FINISHED
        assert len(fake_openai.state.requests) >= 2
        rendered = " ".join(
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "hello conformance" in rendered
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == first.native_session_id
        assert checkpoint.data["persistent_state_store"] == (
            "harnessdeck.openjiuwen.persistent.sqlite"
        )
        assert checkpoint.data["persistent_state_fingerprint"]
        session_id = first.native_session_id
    finally:
        await first.stop()

    resumed = OpenJiuwenPersistentAdapter().create(config)
    await resumed.start(
        _context(
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert resumed.native_session_id == session_id
        third = await resumed.send(HarnessInput("third question after restart"))
        third_events = await collect_turn(resumed, third.turn_id, timeout=40)
        assert terminal_of(third_events).phase is TurnPhase.FINISHED
        rendered = " ".join(
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
        )
        assert "hello conformance" in rendered
        await resumed.delete_session()
        assert resumed.native_session_id != session_id
    finally:
        await resumed.stop()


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


async def test_persistent_tool_turn_emits_tool_lifecycle(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, tools=[_make_add_tool()])
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        phases = [tool.phase for tool in tools]
        assert LifecyclePhase.STARTED in phases or LifecyclePhase.COMPLETED in phases
        completed = next(tool for tool in tools if tool.phase is LifecyclePhase.COMPLETED)
        assert completed.name == "add"
        assert completed.result == "9" or completed.result == 9
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text is not None
        assert "9" in terminal.result.final_text
    finally:
        await harness.stop()


async def test_persistent_approval_pause_and_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="ok")

    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await harness.start(_context(approvals=approve))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        completed = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, ToolEvent)
            and envelope.payload.phase is LifecyclePhase.COMPLETED
        ]
        assert completed and completed[0].name == "add"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "9" in terminal.result.final_text
    finally:
        await harness.stop()


async def test_persistent_approval_denial_continues_without_tool(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    async def deny(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="no")

    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await harness.start(_context(approvals=deny))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert not any(tool.phase is LifecyclePhase.COMPLETED for tool in tools)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "denied" in terminal.result.final_text.lower()
    finally:
        await harness.stop()


async def test_persistent_approval_remember_skips_later_prompts(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    seen: list[ApprovalRequest] = []

    async def approve_for_session(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(
            request_id=request.request_id,
            approved=True,
            reason="remember",
            remember=True,
        )

    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            require_tool_approval=True,
        )
    )
    await harness.start(_context(approvals=approve_for_session))
    try:
        first = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        assert terminal_of(await collect_turn(harness, first.turn_id, timeout=40)).phase is (
            TurnPhase.FINISHED
        )
        assert len(seen) == 1
        second = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        second_terminal = terminal_of(
            await collect_turn(harness, second.turn_id, timeout=40)
        )
        assert second_terminal.phase is TurnPhase.FINISHED
        assert second_terminal.result is not None
        assert "9" in second_terminal.result.final_text
        assert len(seen) == 1
    finally:
        await harness.stop()


async def test_persistent_ask_user_pause_and_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    seen: list[UserInputRequest] = []

    async def answer(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(
            request_id=request.request_id,
            answers={"What color do you prefer?": "Blue"},
        )

    harness = OpenJiuwenPersistentAdapter().create(_config(fake_openai, tmp_path))
    await harness.start(_context(user_inputs=answer))
    try:
        receipt = await harness.send(HarnessInput("ask-user which color"))
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert [q["question"] for q in seen[0].questions] == ["What color do you prefer?"]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "User input received."
        tool_messages = [
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
            if isinstance(message, dict) and message.get("role") == "tool"
        ]
        assert any("Blue" in message for message in tool_messages)
    finally:
        await harness.stop()


async def test_persistent_graceful_abort(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(_config(fake_openai, tmp_path))
    await harness.start(_context())
    try:
        fake_openai.state.release_slow.clear()
        receipt = await harness.send(HarnessInput("slow working request"))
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
        await asyncio.wait_for(first_chunk.wait(), timeout=40)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=40)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
    finally:
        fake_openai.state.release_slow.set()
        await harness.stop()


async def test_persistent_allowed_tools_denies_unlisted_tool(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            tools=[_make_add_tool()],
            allowed_tools=["other_tool"],
        )
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 4 and 5."))
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert not any(tool.phase is LifecyclePhase.COMPLETED for tool in tools)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text is not None
        assert "denied" in terminal.result.final_text.lower()
    finally:
        await harness.stop()


async def test_persistent_model_discovery_selection_and_checkpoint_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    config = _config(
        fake_openai,
        tmp_path,
        models=[
            "fake-model",
            {
                "id": "fake-model-2",
                "display_name": "Fake Two",
                "efforts": ["low", "high"],
            },
        ],
    )
    first = OpenJiuwenPersistentAdapter().create(config)
    await first.start(_context())
    try:
        options = await first.list_models()
        assert [option.id for option in options] == ["fake-model", "fake-model-2"]
        assert options[0].efforts == ()
        assert options[1].display_name == "Fake Two"
        assert options[1].efforts == ("low", "high")

        before = await first.send(HarnessInput("hello before switch"))
        before_terminal = terminal_of(await collect_turn(first, before.turn_id, timeout=40))
        assert before_terminal.phase is TurnPhase.FINISHED
        assert before_terminal.result is not None
        assert before_terminal.result.metadata["model"] == "fake-model"
        assert fake_openai.state.requests[-1]["model"] == "fake-model"

        await first.set_model(ModelSelection(model="fake-model-2"))
        after = await first.send(HarnessInput("hello after switch"))
        after_terminal = terminal_of(await collect_turn(first, after.turn_id, timeout=40))
        assert after_terminal.phase is TurnPhase.FINISHED
        assert after_terminal.result is not None
        assert after_terminal.result.metadata["model"] == "fake-model-2"
        assert fake_openai.state.requests[-1]["model"] == "fake-model-2"

        with pytest.raises(ConfigurationError, match="unknown openjiuwen model"):
            await first.set_model(ModelSelection(model="missing"))
        with pytest.raises(ConfigurationError, match="unknown effort"):
            await first.set_model(ModelSelection(effort="extreme"))
        assert first.current_model == "fake-model-2"

        await first.set_model(ModelSelection(effort="high"))
        effort = await first.send(HarnessInput("hello high effort"))
        effort_terminal = terminal_of(await collect_turn(first, effort.turn_id, timeout=40))
        assert effort_terminal.phase is TurnPhase.FINISHED
        assert effort_terminal.result is not None
        assert effort_terminal.result.metadata["model"] == "fake-model-2"
        assert fake_openai.state.requests[-1].get("reasoning_effort") == "high"
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.data["model"] == "fake-model-2"
        assert checkpoint.data["reasoning_effort"] == "high"
    finally:
        await first.stop()

    resumed = OpenJiuwenPersistentAdapter().create(config)
    await resumed.start(
        _context(checkpoint=checkpoint, resume_policy=ResumePolicy.REQUIRE)
    )
    try:
        assert resumed.current_model == "fake-model-2"
        receipt = await resumed.send(HarnessInput("resumed model turn"))
        terminal = terminal_of(await collect_turn(resumed, receipt.turn_id, timeout=40))
        assert terminal.phase is TurnPhase.FINISHED
        assert fake_openai.state.requests[-1]["model"] == "fake-model-2"
        assert fake_openai.state.requests[-1].get("reasoning_effort") == "high"
    finally:
        await resumed.stop()


async def test_persistent_window_management_spec(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, persistent_window_management=True)
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("hello window"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=40))
        assert terminal.phase is TurnPhase.FINISHED
        assert "window_management" in harness._pa_spec.enabled_features
        all_tool_names = {
            str((tool.get("function") or {}).get("name", ""))
            for request in fake_openai.state.requests
            for tool in request.get("tools", [])
            if isinstance(tool, dict)
        }
        assert "search_session_history" in all_tool_names
    finally:
        await harness.stop()


async def test_persistent_workspace_read(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    (tmp_path / "hello.txt").write_text("workspace secret", encoding="utf-8")
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, persistent_workspace_read=True)
    )
    await harness.start(_context(workspace=str(tmp_path)))
    try:
        read_receipt = await harness.send(HarnessInput("workspace-read please"))
        read_events = await collect_turn(harness, read_receipt.turn_id, timeout=40)
        read_terminal = terminal_of(read_events)
        assert read_terminal.phase is TurnPhase.FINISHED, read_terminal.result
        tool_names = {
            str((tool.get("function") or {}).get("name", ""))
            for tool in fake_openai.state.requests[-1].get("tools", [])
            if isinstance(tool, dict)
        }
        assert {"read_file", "list_files"} <= tool_names
        tool_messages = [
            str(message.get("content", ""))
            for message in fake_openai.state.requests[-1]["messages"]
            if isinstance(message, dict) and message.get("role") == "tool"
        ]
        assert any("workspace secret" in message for message in tool_messages)
    finally:
        await harness.stop()


async def test_persistent_workspace_write(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenPersistentAdapter().create(
        _config(
            fake_openai,
            tmp_path,
            persistent_workspace_read=True,
            persistent_workspace_write=True,
        )
    )
    await harness.start(_context(workspace=str(tmp_path)))
    try:
        write_receipt = await harness.send(HarnessInput("workspace-write please"))
        write_events = await collect_turn(harness, write_receipt.turn_id, timeout=40)
        write_terminal = terminal_of(write_events)
        assert write_terminal.phase is TurnPhase.FINISHED, write_terminal.result
        assert (tmp_path / "written.txt").read_text(encoding="utf-8") == (
            "hello from persistent agent"
        )
    finally:
        await harness.stop()


async def test_persistent_structured_output_capture_and_missing(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "integer"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, output_schema=schema)
    )
    try:
        await harness.start(_context())
        receipt = await harness.send(HarnessInput("structured answer please"))
        events = await collect_turn(harness, receipt.turn_id, timeout=40)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert terminal.result.structured_output == {"answer": 42}
        assert terminal.result.final_text == '{"answer": 42}'
        tools = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, ToolEvent)
        ]
        assert any(
            tool.name == "structured_output" and tool.phase is LifecyclePhase.COMPLETED
            for tool in tools
        )
    finally:
        await harness.stop()

    missing = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, output_schema=schema)
    )
    await missing.start(_context())
    try:
        receipt = await missing.send(
            HarnessInput("please answer normally, no-structured-please")
        )
        events = await collect_turn(missing, receipt.turn_id, timeout=40)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        assert terminal.result.error.code == "openjiuwen_structured_output_missing"
    finally:
        await missing.stop()


async def test_persistent_mcp_tool_turn(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "mcp_fixture_server.py"
    pid_file = tmp_path / "mcp.pid"
    server = {
        "name": "fixture",
        "transport": "stdio",
        "command": [sys.executable, str(fixture)],
        "env": {"HARNESSDECK_MCP_PID_FILE": str(pid_file)},
        "timeout_s": 20,
    }
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, mcp_servers=[server])
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(
            HarnessInput("Use the mcp fixture tool to add 10 and 20. Reply with just the number.")
        )
        events = await collect_turn(harness, receipt.turn_id, timeout=30)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None
        assert "30" in (terminal.result.final_text or "")
        assert pid_file.is_file()
    finally:
        await harness.stop()


async def test_persistent_skill_directory_is_prompted(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    skill_dir = tmp_path / "skills" / "domain-guide"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: domain-guide\n"
        "description: Use this skill for the release checklist.\n"
        "---\n"
        "\n"
        "# Domain guide\n"
        "\n"
        "Follow the release checklist and answer with COBALT-SKILL.\n",
        encoding="utf-8",
    )
    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, skills=[str(skill_dir)])
    )
    await harness.start(_context())
    try:
        receipt = await harness.send(HarnessInput("hello skill"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=40))
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        all_text = " ".join(
            str(message.get("content", ""))
            for request in fake_openai.state.requests
            for message in request.get("messages", [])
            if isinstance(message, dict)
        )
        assert "domain-guide" in all_text
        assert "release checklist" in all_text
    finally:
        await harness.stop()


async def test_persistent_rejects_unsupported_tool_configuration(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    class _Rail:
        def get_callbacks(self) -> dict[str, Any]:
            return {}

    harness = OpenJiuwenPersistentAdapter().create(
        _config(fake_openai, tmp_path, rails=[_Rail()])
    )
    with pytest.raises(ConfigurationError, match="does not support"):
        await harness.start(_context())
    await harness.stop()
