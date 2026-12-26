from __future__ import annotations

import pytest

from harnessdeck import (
    Capability,
    CheckpointError,
    ConfigurationError,
    DriverNotFoundError,
    HarnessContext,
    HarnessState,
    ModelSelection,
    ProtocolError,
    ResumePolicy,
    Runtime,
    StateError,
    TurnStatus,
)
from harnessdeck.drivers.mock import MockProvider
from harnessdeck.runtime import ProviderRegistry, default_registry
from tests.contract.helpers import collect_turn


def test_registry_registration_lookup_and_errors() -> None:
    registry = ProviderRegistry()
    assert registry.names() == ()
    with pytest.raises(DriverNotFoundError):
        registry.get("mock")

    provider = MockProvider()
    assert registry.register(provider) is provider
    assert registry.names() == ("mock",)
    assert registry.get("mock") is provider
    assert registry.infos()["mock"].name == "mock"
    assert registry.create("mock").info.name == "mock"

    with pytest.raises(ConfigurationError):
        registry.register(MockProvider())
    replacement = MockProvider()
    assert registry.register(replacement, replace=True) is replacement
    assert registry.get("mock") is replacement

    registry.unregister("mock")
    assert registry.names() == ()
    registry.unregister("missing")

    with pytest.raises(TypeError):
        registry.register(object())  # type: ignore[arg-type]


def test_registry_accepts_a_factory_and_validates_it() -> None:
    registry = ProviderRegistry()
    created = registry.register(MockProvider)
    assert created.info.name == "mock"

    with pytest.raises(TypeError):
        registry.register(lambda: object())  # type: ignore[arg-type,return-value]


def test_default_registry_contains_mock() -> None:
    registry = default_registry(load_entry_points=False)
    assert "mock" in registry.names()


async def test_runtime_run_and_checkpoint_resume() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    assert runtime.drivers() == ("mock", "openjiuwen")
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


async def test_runtime_unknown_driver_and_bad_config() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    with pytest.raises(DriverNotFoundError):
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


async def test_turn_events_rejects_wrong_turn_id(provider) -> None:
    harness = provider.create()
    await harness.start(HarnessContext())
    first = await harness.send("one")
    with pytest.raises(ProtocolError):
        await collect_turn(harness, "not-" + first.turn_id)
    # A mismatched turn view consumes up to the first STARTED event and then
    # fails loudly; stop to clean up this cycle.
    await harness.stop()


async def test_capabilities_and_model_listing_via_session() -> None:
    runtime = Runtime(default_registry(load_entry_points=False))
    async with await runtime.open("mock") as session:
        options = await session.list_models()
        assert [option.id for option in options] == ["mock-fast", "mock-smart"]
        await session.set_model(ModelSelection(model="mock-smart"))
        result = await session.run("hello")
        assert result.metadata["model"] == "mock-smart"
