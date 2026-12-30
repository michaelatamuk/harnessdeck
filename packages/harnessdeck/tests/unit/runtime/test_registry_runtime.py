from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck import (
    Capability,
    CheckpointError,
    ConfigurationError,
    HarnessContext,
    HarnessInfo,
    HarnessNotFoundError,
    HarnessState,
    HostTool,
    McpServerSpec,
    ModelSelection,
    ProtocolError,
    ResumePolicy,
    Runtime,
    Skill,
    StateError,
    TurnStatus,
    UserInputRequest,
    UserInputResponse,
)
from harnessdeck.harnesses.mock import MockAdapter
from harnessdeck.runtime import HarnessRegistry, default_registry
from harnessdeck.testing import collect_turn


def test_registry_registration_lookup_and_errors() -> None:
    registry = HarnessRegistry()
    assert registry.names() == ()
    with pytest.raises(HarnessNotFoundError):
        registry.get("mock")

    adapter = MockAdapter()
    assert registry.register(adapter) is adapter
    assert registry.names() == ("mock",)
    assert registry.get("mock") is adapter
    assert registry.infos()["mock"].name == "mock"
    assert registry.create("mock").info.name == "mock"

    with pytest.raises(ConfigurationError):
        registry.register(MockAdapter())
    replacement = MockAdapter()
    assert registry.register(replacement, replace=True) is replacement
    assert registry.get("mock") is replacement

    registry.unregister("mock")
    assert registry.names() == ()
    registry.unregister("missing")

    with pytest.raises(TypeError):
        registry.register(object())  # type: ignore[arg-type]


def test_registry_accepts_a_class_and_factory_and_instantiates_them() -> None:
    registry = HarnessRegistry()
    created = registry.register(MockAdapter)
    assert isinstance(created, MockAdapter), "an adapter class must be instantiated, not stored as a class"
    assert created.info.name == "mock"
    assert registry.create("mock").info.name == "mock"

    registry.unregister("mock")
    factory_created = registry.register(lambda: MockAdapter())
    assert isinstance(factory_created, MockAdapter)
    assert registry.create("mock").info.name == "mock"

    with pytest.raises(TypeError, match="HarnessInfo"):
        registry.register(lambda: object())  # type: ignore[arg-type,return-value]


def test_registry_rejects_incomplete_adapter_surfaces() -> None:
    registry = HarnessRegistry()

    class _BadInfo:
        info = object()

        def create(self, config=None):  # type: ignore[no-untyped-def]
            return None

    class _NoCreate:
        info = HarnessInfo(name="broken", version="0.1.0")

    with pytest.raises(TypeError, match="HarnessInfo"):
        registry.register(_BadInfo())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="create"):
        registry.register(_NoCreate())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="instance, a class, or a zero-argument factory"):
        registry.register(object())  # type: ignore[arg-type]


def test_load_entry_points_instantiates_external_adapter(monkeypatch) -> None:
    import harnessdeck.runtime.registry as registry_module

    class _Entry:
        name = "mock"

        @staticmethod
        def load():
            return MockAdapter

    registry = HarnessRegistry()
    monkeypatch.setattr(registry_module, "entry_points", lambda group: [_Entry()])
    registry.load_entry_points()
    adapter = registry.get("mock")
    assert isinstance(adapter, MockAdapter)
    assert registry.create("mock").info.name == "mock"


async def test_runtime_rejects_bad_harness_object_from_adapter() -> None:

    class _BadHarnessAdapter:
        info = HarnessInfo(name="broken", version="0.1.0")

        def create(self, config=None):  # type: ignore[no-untyped-def]
            return object()

    registry = default_registry(load_entry_points=False)
    registry.register(_BadHarnessAdapter(), replace=False)  # type: ignore[arg-type]
    runtime = Runtime(registry)
    with pytest.raises(ConfigurationError, match="did not return a Harness-compatible object"):
        await runtime.open("broken")


def test_default_registry_contains_mock() -> None:
    registry = default_registry(load_entry_points=False)
    assert "mock" in registry.names()


async def test_runtime_run_and_checkpoint_resume() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    assert runtime.harnesses() == (
        "acp",
        "claude",
        "codex",
        "deepseek",
        "mock",
        "openjiuwen",
        "openjiuwen-deep",
        "openjiuwen-persistent",
    )
    assert runtime.info("mock").supports(Capability.CHECKPOINT)

    async with await runtime.open("mock", agent_name="demo") as session:
        assert session.info.name == "mock"
        assert session.native_session_id is not None
        result = await session.run("remember cobalt")
        assert result.status is TurnStatus.COMPLETED
        assert result.final_text == "Stored: cobalt"
        checkpoint = await session.export_checkpoint()
        assert checkpoint is not None
        agent_id = session.agent_id
        native_id = session.native_session_id
    assert session.closed
    assert session.harness.state is HarnessState.STOPPED

    async with await runtime.open(
        "mock",
        checkpoint=checkpoint,
        resume_policy="require",
    ) as resumed:
        assert resumed.agent_id == agent_id
        assert resumed.native_session_id == native_id
        recall = await resumed.run("recall")
        assert recall.final_text == "Memory: cobalt"


async def test_runtime_checkpoint_require_without_one_fails() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    with pytest.raises(CheckpointError):
        await runtime.open("mock", resume_policy=ResumePolicy.REQUIRE)


async def test_runtime_unknown_harness_and_bad_config() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    with pytest.raises(HarnessNotFoundError):
        await runtime.open("missing")
    with pytest.raises(ConfigurationError):
        await runtime.open("mock", config={"unknown": True})
    with pytest.raises(ConfigurationError):
        await runtime.open("mock", config={"event_buffer_capacity": 0})


async def test_session_run_after_close_is_a_state_error() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    session = await runtime.open("mock")
    await session.aclose()
    with pytest.raises(StateError):
        await session.run("hello")
    with pytest.raises(StateError):
        await session.send("hello")
    with pytest.raises(StateError):
        await session.abort()


async def test_turn_events_rejects_wrong_turn_id(adapter) -> None:
    harness = adapter.create()
    await harness.start(HarnessContext())
    first = await harness.send("one")
    with pytest.raises(ProtocolError):
        await collect_turn(harness, "not-" + first.turn_id)
    # A mismatched turn view consumes up to the first STARTED event and then
    # fails loudly; stop to clean up this cycle.
    await harness.stop()


async def test_runtime_passes_user_input_handler_through() -> None:
    seen: list[UserInputRequest] = []

    async def answer(request: UserInputRequest) -> UserInputResponse:
        seen.append(request)
        return UserInputResponse(request_id=request.request_id, text="42")

    runtime = Runtime(default_registry(load_entry_points=False))
    async with await runtime.open("mock", user_inputs=answer) as session:
        result = await session.run("ask:What is the answer?")
        assert result.final_text == "User answered: 42"
        assert len(seen) == 1
        assert seen[0].prompt == "What is the answer?"
        assert session.context.user_inputs is answer


async def test_runtime_passes_portable_host_tool_to_mock() -> None:
    async def add(a: int, b: int) -> int:
        return a + b

    tool = HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
        handler=add,
    )
    runtime = Runtime(default_registry(load_entry_points=False))
    async with await runtime.open("mock", tools=[tool]) as session:
        assert session.context.tools == (tool,)
        result = await session.run('tool:add {"a": 2, "b": 3}')
        assert result.final_text == "Tool add completed: 5"


async def test_runtime_passes_portable_mcp_specs_to_context() -> None:
    spec = McpServerSpec.from_mapping({"name": "local", "command": "python"})
    runtime = Runtime(default_registry(load_entry_points=False))
    remote = {"name": "remote", "transport": "http", "url": "https://x"}
    async with await runtime.open("mock", mcp_servers=[spec, remote]) as session:
        assert len(session.context.mcp_servers) == 2
        assert session.context.mcp_servers[0] is spec
        assert session.context.mcp_servers[1].name == "remote"


async def test_runtime_rejects_bad_portable_tools_and_mcp_specs() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    with pytest.raises(ConfigurationError, match="HostTool"):
        await runtime.open("mock", tools=[object()])  # type: ignore[list-item]
    with pytest.raises(ConfigurationError, match="mapping or McpServerSpec"):
        await runtime.open("mock", mcp_servers=[object()])  # type: ignore[list-item]
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        await runtime.open(
            "mock",
            mcp_servers=[{"name": "same", "command": "python"}, {"name": "SAME", "command": "python"}],
        )


async def test_runtime_composes_portable_skills_into_context_instructions() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    skill = Skill(
        name="release-guide",
        description="How to cut a release.",
        instructions="Run the tests before tagging.",
    )

    async with await runtime.open(
        "mock",
        instructions="You are a release assistant.",
        skills=[skill],
    ) as session:
        instructions = session.context.instructions
        assert instructions.startswith("You are a release assistant.\n\n## Skills")
        assert "### Skill: release-guide" in instructions
        assert "How to cut a release." in instructions
        assert "Run the tests before tagging." in instructions

    async with await runtime.open("mock", instructions="  keep spacing  ") as session:
        assert session.context.instructions == "  keep spacing  "


async def test_runtime_loads_skill_paths_and_rejects_bad_skills(tmp_path: Path) -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    skill_dir = tmp_path / "triage"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: triage\ndescription: Triage failing tests.\n---\n\n"
        "Read the failing log, then name the root cause.\n",
        encoding="utf-8",
    )

    async with await runtime.open("mock", skills=[str(skill_dir)]) as session:
        assert "### Skill: triage" in session.context.instructions
        assert "Read the failing log, then name the root cause." in session.context.instructions

    with pytest.raises(ConfigurationError, match="duplicate skill name"):
        await runtime.open(
            "mock",
            skills=[
                Skill(name="same", instructions="First."),
                Skill(name="SAME", instructions="Second."),
            ],
        )
    with pytest.raises(ConfigurationError, match="Skill instances or paths"):
        await runtime.open("mock", skills=[object()])  # type: ignore[list-item]
    with pytest.raises(ConfigurationError, match="skill path does not exist"):
        await runtime.open("mock", skills=[tmp_path / "missing"])


async def test_capabilities_and_model_listing_via_session() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    async with await runtime.open("mock") as session:
        options = await session.list_models()
        assert [option.id for option in options] == ["mock-fast", "mock-smart"]
        await session.set_model(ModelSelection(model="mock-smart"))
        result = await session.run("hello")
        assert result.metadata["model"] == "mock-smart"
