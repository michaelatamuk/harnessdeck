"""Model discovery and selection conformance checks."""

from __future__ import annotations

from ...core import Capability, ConfigurationError, HarnessInput, ModelSelection, TurnPhase
from ..assertions import assert_turn_invariants, collect_turn, terminal_of
from ..conformance import ConformanceProfile


async def _expect_configuration_error(awaitable: object) -> None:
    try:
        await awaitable  # type: ignore[misc]
    except ConfigurationError:
        return
    raise AssertionError("expected ConfigurationError")


async def check_model_discovery_and_selection(profile: ConformanceProfile) -> None:
    """Configured models are listed, selected, validated, and reported."""

    scenario = profile.scenario("models")
    info = scenario.adapter.info
    if not (
        info.supports(Capability.MODEL_DISCOVERY)
        and info.supports(Capability.MODEL_SELECTION)
    ):
        return
    assert scenario.model_ids
    assert scenario.default_model is not None
    assert scenario.target_model is not None
    assert scenario.follow_up_prompt is not None

    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        options = await harness.list_models()
        assert [option.id for option in options] == list(scenario.model_ids)

        first = await harness.send(HarnessInput(scenario.prompt))
        first_events = await collect_turn(harness, first.turn_id, timeout=20)
        assert_turn_invariants(first_events, first.turn_id)
        first_terminal = terminal_of(first_events)
        assert first_terminal.phase is TurnPhase.FINISHED
        assert first_terminal.result is not None
        assert first_terminal.result.metadata["model"] == scenario.default_model

        await harness.set_model(ModelSelection(model=scenario.target_model))
        second = await harness.send(HarnessInput(scenario.follow_up_prompt))
        second_terminal = terminal_of(await collect_turn(harness, second.turn_id, timeout=20))
        assert second_terminal.result is not None
        assert second_terminal.result.metadata["model"] == scenario.target_model

        if scenario.supports_effort:
            await harness.set_model(ModelSelection(model=scenario.target_model, effort="high"))
            effort_receipt = await harness.send(HarnessInput("effort selected"))
            effort_terminal = terminal_of(
                await collect_turn(harness, effort_receipt.turn_id, timeout=20)
            )
            assert effort_terminal.result is not None
            assert effort_terminal.result.metadata.get("effort") == "high"
        else:
            await _expect_configuration_error(
                harness.set_model(ModelSelection(model=scenario.target_model, effort="high"))
            )

        await _expect_configuration_error(
            harness.set_model(ModelSelection(model="does-not-exist"))
        )
        if scenario.supports_effort:
            await _expect_configuration_error(
                harness.set_model(ModelSelection(effort="extreme"))
            )

        third = await harness.send(HarnessInput("still selected model"))
        third_terminal = terminal_of(await collect_turn(harness, third.turn_id, timeout=20))
        assert third_terminal.phase is TurnPhase.FINISHED
        assert third_terminal.result is not None
        assert third_terminal.result.metadata["model"] == scenario.target_model
    finally:
        await harness.stop()


__all__ = ["check_model_discovery_and_selection"]
