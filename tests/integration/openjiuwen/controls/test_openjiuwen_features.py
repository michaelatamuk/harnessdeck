"""Integration tests for openJiuwen model, tool policy, and request options."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck import (
    AbortMode,
    ApprovalRequest,
    ApprovalResponse,
    CheckpointError,
    ConfigurationError,
    HarnessInput,
    HarnessState,
    HostTool,
    LifecyclePhase,
    ModelSelection,
    ResumePolicy,
    Runtime,
    ToolEvent,
    TurnPhase,
    default_registry,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from harnessdeck.testing import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import (
    config_for,
    context_for,
    make_add_tool,
    make_async_add_tool,
    make_exploding_tool,
    make_large_output_tool,
)


async def test_runtime_host_tool_works_on_openjiuwen(fake_openai: FakeOpenAIServer) -> None:
    async def add(a: float, b: float) -> float:
        return a + b

    tool = HostTool(
        name="add",
        description="Add two numbers and return their sum.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
        handler=add,
    )
    runtime = Runtime(default_registry(load_entry_points=False))
    async with await runtime.open(
        "openjiuwen",
        agent_id="host-tool-agent",
        agent_name="openjiuwen-host-tool",
        workspace=".",
        instructions="You are a test agent for HarnessDeck.",
        config=config_for(fake_openai),
        tools=[tool],
    ) as session:
        receipt = await session.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(session.harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [item.phase for item in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
        assert tools[1].result == 3
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "The answer is 3."


async def test_duplicate_portable_and_native_tool_names_are_rejected(
    fake_openai: FakeOpenAIServer,
) -> None:
    async def duplicate_add(a: float, b: float) -> float:
        return a + b

    host_tool = HostTool(
        name="ADD",
        description="Duplicate name with different case.",
        handler=duplicate_add,
    )
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, tools=[make_add_tool()]))
    with pytest.raises(ConfigurationError, match="duplicate openjiuwen tool name"):
        await harness.start(context_for(tools=(host_tool,)))
    assert harness.state is HarnessState.NEW
    await harness.stop()


async def test_model_discovery_and_selection(fake_openai: FakeOpenAIServer) -> None:
    config = config_for(
        fake_openai,
        models=[
            "fake-model",
            {
                "id": "fake-model-2",
                "display_name": "Fake Two",
                "efforts": ["low", "high"],
            },
        ],
    )
    harness = OpenJiuwenAdapter().create(config)
    await harness.start(context_for())
    try:
        options = await harness.list_models()
        assert [option.id for option in options] == ["fake-model", "fake-model-2"]
        assert options[0].efforts == ()
        assert options[1].display_name == "Fake Two"
        assert options[1].efforts == ("low", "high")

        first = await harness.send(HarnessInput("hello before switch"))
        first_terminal = terminal_of(await collect_turn(harness, first.turn_id, timeout=20))
        assert first_terminal.phase is TurnPhase.FINISHED
        assert first_terminal.result is not None
        assert first_terminal.result.metadata["model"] == "fake-model"
        assert fake_openai.state.requests[-1]["model"] == "fake-model"

        await harness.set_model(ModelSelection(model="fake-model-2"))
        second = await harness.send(HarnessInput("hello after switch"))
        second_terminal = terminal_of(await collect_turn(harness, second.turn_id, timeout=20))
        assert second_terminal.phase is TurnPhase.FINISHED
        assert second_terminal.result is not None
        assert second_terminal.result.metadata["model"] == "fake-model-2"
        assert fake_openai.state.requests[-1]["model"] == "fake-model-2"

        with pytest.raises(ConfigurationError, match="unknown openjiuwen model"):
            await harness.set_model(ModelSelection(model="missing"))
        with pytest.raises(ConfigurationError, match="unknown effort"):
            await harness.set_model(ModelSelection(effort="extreme"))
        assert harness.current_model == "fake-model-2"

        await harness.set_model(ModelSelection(effort="high"))
        effort = await harness.send(HarnessInput("hello high effort"))
        effort_terminal = terminal_of(await collect_turn(harness, effort.turn_id, timeout=20))
        assert effort_terminal.phase is TurnPhase.FINISHED
        assert effort_terminal.result is not None
        assert effort_terminal.result.metadata["effort"] == "high"
        assert fake_openai.state.requests[-1]["reasoning_effort"] == "high"
    finally:
        await harness.stop()


async def test_selected_model_is_restored_from_checkpoint(
    fake_openai: FakeOpenAIServer, tmp_path
) -> None:
    config = config_for(
        fake_openai,
        models=["fake-model", "fake-model-2"],
        checkpoint_db_path=str(tmp_path / "model-checkpoints.db"),
    )
    first = OpenJiuwenAdapter().create(config)
    await first.start(context_for(agent_id="model-agent", host_session_id="model-host"))
    try:
        await first.set_model(ModelSelection(model="fake-model-2"))
        receipt = await first.send(HarnessInput("first with chosen model"))
        assert terminal_of(await collect_turn(first, receipt.turn_id, timeout=20)).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.data["model"] == "fake-model-2"
    finally:
        await first.stop()

    second = OpenJiuwenAdapter().create(config)
    await second.start(
        context_for(
            agent_id="model-agent",
            host_session_id="model-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        assert second.current_model == "fake-model-2"
        receipt = await second.send(HarnessInput("resumed model turn"))
        terminal = terminal_of(await collect_turn(second, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        assert fake_openai.state.requests[-1]["model"] == "fake-model-2"
    finally:
        await second.stop()


async def test_request_options_and_custom_headers_are_forwarded(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(
            fake_openai,
            temperature=0.25,
            top_p=0.8,
            max_tokens=77,
            custom_headers={"X-HarnessDeck-Test": "present"},
        )
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("hello options"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        body = fake_openai.state.requests[-1]
        assert body["temperature"] == 0.25
        assert body["top_p"] == 0.8
        assert body["max_tokens"] == 77
        headers = {key.lower(): value for key, value in fake_openai.state.headers[-1].items()}
        assert headers.get("x-harnessdeck-test") == "present"
        assert "authorization" in headers
    finally:
        await harness.stop()


async def test_reasoning_config_is_forwarded_and_restored(
    fake_openai: FakeOpenAIServer, tmp_path
) -> None:
    config = config_for(
        fake_openai,
        model_provider="DeepSeek",
        reasoning={"mode": "enabled", "effort": "high", "budget_tokens": 2048},
        models=[{"id": "fake-model", "efforts": ["low", "high"]}],
        checkpoint_db_path=str(tmp_path / "reasoning-checkpoints.db"),
    )
    first = OpenJiuwenAdapter().create(config)
    await first.start(context_for(agent_id="reasoning-agent", host_session_id="reasoning-host"))
    try:
        receipt = await first.send(HarnessInput("hello reasoning"))
        terminal = terminal_of(await collect_turn(first, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.metadata["effort"] == "high"
        body = fake_openai.state.requests[-1]
        assert body.get("reasoning_effort") == "high"
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.data["reasoning_effort"] == "high"
    finally:
        await first.stop()

    second = OpenJiuwenAdapter().create(config)
    await second.start(
        context_for(
            agent_id="reasoning-agent",
            host_session_id="reasoning-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        receipt = await second.send(HarnessInput("resumed reasoning"))
        terminal = terminal_of(await collect_turn(second, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.metadata["effort"] == "high"
        assert fake_openai.state.requests[-1].get("reasoning_effort") == "high"
    finally:
        await second.stop()


async def test_delete_session_clears_context_and_checkpoint(
    fake_openai: FakeOpenAIServer, tmp_path
) -> None:
    db_path = str(tmp_path / "delete-checkpoints.db")
    config = config_for(fake_openai, checkpoint_db_path=db_path)
    harness = OpenJiuwenAdapter().create(config)
    await harness.start(context_for(agent_id="delete-agent", host_session_id="delete-host"))
    try:
        first = await harness.send(HarnessInput("remember delete me"))
        terminal = terminal_of(await collect_turn(harness, first.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        old_checkpoint = await harness.export_checkpoint()
        old_session = harness.native_session_id
        assert old_checkpoint is not None and old_session

        await harness.delete_session()
        assert await harness.export_checkpoint() is None
        assert harness.native_session_id and harness.native_session_id != old_session

        follow_up = await harness.send(HarnessInput("hello after delete"))
        follow_terminal = terminal_of(await collect_turn(harness, follow_up.turn_id, timeout=20))
        assert follow_terminal.phase is TurnPhase.FINISHED
        assert follow_terminal.result is not None
        assert follow_terminal.result.final_text == "Hello from fake!"
        new_checkpoint = await harness.export_checkpoint()
        assert new_checkpoint is not None
        assert new_checkpoint.native_session_id == harness.native_session_id
    finally:
        await harness.stop()

    stale = OpenJiuwenAdapter().create(config)
    with pytest.raises(CheckpointError):
        await stale.start(
            context_for(
                agent_id="delete-agent",
                host_session_id="delete-host",
                checkpoint=old_checkpoint,
                resume_policy=ResumePolicy.REQUIRE,
            )
        )
    await stale.stop()


async def test_require_tool_approval_allow_path(fake_openai: FakeOpenAIServer) -> None:
    seen: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> ApprovalResponse:
        seen.append(request)
        return ApprovalResponse(request_id=request.request_id, approved=True, reason="looks safe")

    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], require_tool_approval=True)
    )
    await harness.start(context_for(approvals=approve))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert len(seen) == 1
        assert seen[0].tool_name == "add"
        assert dict(seen[0].arguments) == {"a": 1, "b": 2}
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None and terminal.result.final_text == "The answer is 3."
    finally:
        await harness.stop()


async def test_require_tool_approval_deny_path(fake_openai: FakeOpenAIServer) -> None:
    async def deny(request: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(request_id=request.request_id, approved=False, reason="not allowed")

    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], require_tool_approval=True)
    )
    await harness.start(context_for(approvals=deny))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
        assert tools[1].error == "approval denied: not allowed"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The tool call was denied."
    finally:
        await harness.stop()


async def test_require_tool_approval_fails_closed_without_handler(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], require_tool_approval=True)
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await asyncio.wait_for(collect_turn(harness, receipt.turn_id, timeout=20), timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
        assert tools[1].error == "approval denied: no approval handler is configured"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The tool call was denied."
    finally:
        await harness.stop()


async def test_require_tool_approval_handler_exception_or_timeout_fails_closed(
    fake_openai: FakeOpenAIServer,
) -> None:
    async def timing_out(request: ApprovalRequest) -> ApprovalResponse:
        raise TimeoutError("host approval timed out")

    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], require_tool_approval=True)
    )
    await harness.start(context_for(approvals=timing_out))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
        assert tools[1].error == "approval denied: approval handler failed"
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The tool call was denied."
        assert "timed out" not in (tools[1].error or "")
    finally:
        await harness.stop()


async def test_abort_cancels_pending_openjiuwen_approval(fake_openai: FakeOpenAIServer) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow_approval(request: ApprovalRequest) -> ApprovalResponse:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ApprovalResponse(request_id=request.request_id, approved=True)

    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], require_tool_approval=True)
    )
    await harness.start(context_for(approvals=slow_approval))
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=20))
        await asyncio.wait_for(started.wait(), timeout=20)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert cancelled.is_set()
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_tool_allowlist_blocks_unlisted_tools(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], allowed_tools=["other_tool"])
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.FAILED]
        assert tools[1].error is not None and "not in allowed_tools" in tools[1].error
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "The tool call was denied."
    finally:
        await harness.stop()


async def test_tool_allowlist_permits_listed_tool_without_approval(
    fake_openai: FakeOpenAIServer,
) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_add_tool()], allowed_tools=["add"])
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert [tool.phase for tool in tools] == [LifecyclePhase.STARTED, LifecyclePhase.COMPLETED]
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_custom_native_rails_are_registered(fake_openai: FakeOpenAIServer) -> None:
    from openjiuwen.core.single_agent.rail.base import AgentRail

    events: list[str] = []

    class _RecordingRail(AgentRail):
        async def before_invoke(self, ctx: Any) -> None:
            events.append("before_invoke")

    harness = OpenJiuwenAdapter().create(config_for(fake_openai, rails=[_RecordingRail()]))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("hello rails"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        assert events == ["before_invoke"]
    finally:
        await harness.stop()


async def test_async_native_tool_is_supported(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_async_add_tool()])
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Please use the tool to add 1 and 2."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert LifecyclePhase.COMPLETED in [tool.phase for tool in tools]
        completed = next(tool for tool in tools if tool.phase is LifecyclePhase.COMPLETED)
        assert completed.result == 3
    finally:
        await harness.stop()


async def test_native_tool_exception_emits_failed_tool_event(fake_openai: FakeOpenAIServer) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, tools=[make_exploding_tool()], max_iterations=4)
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Use the explode tool, please."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        assert LifecyclePhase.STARTED in [tool.phase for tool in tools]
        assert LifecyclePhase.FAILED in [tool.phase for tool in tools]
        failed = next(tool for tool in tools if tool.phase is LifecyclePhase.FAILED)
        assert "exploded" in (failed.error or "")
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def test_large_tool_result_is_preserved(fake_openai: FakeOpenAIServer) -> None:
    tool = make_large_output_tool(size=20_000)
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, tools=[tool]))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("Use the blowup tool, please."))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        completed = next(tool for tool in tools if tool.phase is LifecyclePhase.COMPLETED)
        assert isinstance(completed.result, str) and len(completed.result) == 20_000
    finally:
        await harness.stop()
