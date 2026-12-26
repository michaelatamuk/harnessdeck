"""Checkpoint export, resume, ownership, and fallback conformance checks."""

from __future__ import annotations

from dataclasses import replace

from ...core import Capability, CheckpointError, HarnessInput, ResumePolicy, TurnPhase
from ..assertions import assert_turn_invariants, collect_turn, terminal_of
from ..conformance import ConformanceProfile


async def check_checkpoint_resume_and_validation(profile: ConformanceProfile) -> None:
    """Checkpoint export, REQUIRE resume, ownership, NEW, and IF_AVAILABLE."""

    agent_id = "conformance-agent"
    host_session_id = "conformance-session"
    write = profile.scenario(
        "checkpoint_write", agent_id=agent_id, host_session_id=host_session_id
    )
    harness = write.adapter.create()
    await harness.start(write.context)
    native_id = harness.native_session_id
    try:
        assert native_id
        receipt = await harness.send(HarnessInput(write.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.harness == profile.harness_name
        assert checkpoint.agent_id == agent_id
        assert checkpoint.host_session_id == host_session_id
        assert checkpoint.native_session_id == native_id
        assert checkpoint.sequence >= 2
    finally:
        await harness.stop()

    read = profile.scenario(
        "checkpoint_read",
        agent_id=agent_id,
        host_session_id=host_session_id,
        checkpoint=checkpoint,
        resume_policy=ResumePolicy.REQUIRE,
    )
    resumed = read.adapter.create()
    await resumed.start(read.context)
    try:
        assert resumed.native_session_id == native_id
        recall = await resumed.send(HarnessInput(read.prompt))
        recall_events = await collect_turn(resumed, recall.turn_id, timeout=20)
        recall_terminal = terminal_of(recall_events)
        assert recall_terminal.phase is TurnPhase.FINISHED
        assert recall_terminal.result is not None
        if read.expected_text is not None:
            assert recall_terminal.result.final_text == read.expected_text
    finally:
        await resumed.stop()

    # Absent checkpoint with REQUIRE must fail instead of silently starting fresh.
    missing = profile.scenario(
        "checkpoint_read",
        agent_id=agent_id,
        host_session_id=host_session_id,
        resume_policy=ResumePolicy.REQUIRE,
    )
    missing_harness = missing.adapter.create()
    try:
        await missing_harness.start(missing.context)
    except CheckpointError:
        pass
    else:
        raise AssertionError("REQUIRE without a checkpoint should raise CheckpointError")
    finally:
        await missing_harness.stop()

    # Ownership is validated before an adapter may resume.
    wrong_harness = profile.scenario(
        "checkpoint_read",
        agent_id=agent_id,
        host_session_id=host_session_id,
        checkpoint=replace(checkpoint, harness="someone-else"),
        resume_policy=ResumePolicy.REQUIRE,
    )
    wrong = wrong_harness.adapter.create()
    try:
        await wrong.start(wrong_harness.context)
    except CheckpointError:
        pass
    else:
        raise AssertionError("wrong-harness checkpoint should raise CheckpointError")
    finally:
        await wrong.stop()

    # NEW ignores a supplied checkpoint and starts an independent session.
    fresh = profile.scenario(
        "checkpoint_read",
        agent_id=agent_id,
        host_session_id=host_session_id,
        checkpoint=checkpoint,
        resume_policy=ResumePolicy.NEW,
    )
    fresh_harness = fresh.adapter.create()
    await fresh_harness.start(fresh.context)
    try:
        assert fresh_harness.native_session_id != native_id
        recall_fresh = await fresh_harness.send(HarnessInput(fresh.prompt))
        fresh_events = await collect_turn(fresh_harness, recall_fresh.turn_id, timeout=20)
        fresh_terminal = terminal_of(fresh_events)
        assert fresh_terminal.phase is TurnPhase.FINISHED
        assert fresh_terminal.result is not None
        if fresh.fresh_expected_text is not None:
            assert fresh_terminal.result.final_text == fresh.fresh_expected_text
    finally:
        await fresh_harness.stop()

    # IF_AVAILABLE with an unknown native session falls back to a fresh session.
    unknown = profile.scenario(
        "checkpoint_read",
        agent_id=agent_id,
        host_session_id=host_session_id,
        checkpoint=replace(
            checkpoint,
            native_session_id="00000000-0000-0000-0000-000000000000",
        ),
        resume_policy=ResumePolicy.IF_AVAILABLE,
    )
    optional = unknown.adapter.create()
    await optional.start(unknown.context)
    try:
        assert optional.native_session_id != native_id
    finally:
        await optional.stop()


async def check_delete_session_removes_saved_state(profile: ConformanceProfile) -> None:
    """When advertised, delete_session clears saved state and the harness recovers."""

    write = profile.scenario("checkpoint_write", agent_id="delete-agent", host_session_id="delete-host")
    if not write.adapter.info.supports(Capability.DELETE_SESSION):
        return
    harness = write.adapter.create()
    await harness.start(write.context)
    try:
        receipt = await harness.send(HarnessInput(write.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        native_id = harness.native_session_id

        await harness.delete_session()
        assert await harness.export_checkpoint() is None
        assert harness.native_session_id and harness.native_session_id != native_id
        assert checkpoint.native_session_id == native_id

        recovery = profile.scenario("plain")
        follow_up = await harness.send(HarnessInput(recovery.prompt))
        follow_events = await collect_turn(harness, follow_up.turn_id, timeout=20)
        follow_terminal = terminal_of(follow_events)
        assert follow_terminal.phase is TurnPhase.FINISHED
        assert follow_terminal.result is not None
        if recovery.expected_text is not None:
            assert follow_terminal.result.final_text == recovery.expected_text
    finally:
        await harness.stop()

    if write.adapter.info.supports(Capability.CHECKPOINT):
        stale = profile.scenario(
            "checkpoint_read",
            agent_id="delete-agent",
            host_session_id="delete-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
        stale_harness = stale.adapter.create()
        try:
            await stale_harness.start(stale.context)
        except CheckpointError:
            pass
        else:
            raise AssertionError("deleted checkpoint session should not be resumable")
        finally:
            await stale_harness.stop()


__all__ = [
    "check_checkpoint_resume_and_validation",
    "check_delete_session_removes_saved_state",
]
