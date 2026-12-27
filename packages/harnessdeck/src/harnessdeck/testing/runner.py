"""Run the packaged conformance checks against one adapter profile."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from .checks import (
    check_abort_cancels_active_turn_and_continues,
    check_abort_cancels_pending_approval,
    check_abort_cancels_pending_user_input,
    check_abort_while_paused_ends_turn,
    check_approval_allow_path,
    check_approval_deny_path,
    check_approval_fails_closed_without_handler,
    check_approval_handler_exception_fails_closed,
    check_checkpoint_resume_and_validation,
    check_concurrent_stop_is_serialized,
    check_delete_session_removes_saved_state,
    check_event_stream_has_single_consumer_lease,
    check_failed_turn_is_structured_and_recovers,
    check_follow_up_turns_do_not_interleave,
    check_model_discovery_and_selection,
    check_operations_fail_loudly_when_unavailable,
    check_pause_resume_suspends_and_continues,
    check_portable_host_tool_error_emits_failed_event,
    check_portable_host_tool_is_invoked,
    check_protocols_and_initial_state,
    check_start_stop_is_idempotent,
    check_steer_is_applied_to_active_turn,
    check_stop_before_start,
    check_stop_during_active_turn_aborts_and_closes,
    check_stop_while_paused_finishes_cycle,
    check_text_turn_streams_and_completes,
    check_user_input_fails_without_handler,
    check_user_input_request_receives_host_answer,
)
from .conformance import ConformanceProfile

Check = Callable[[ConformanceProfile], Awaitable[None]]

ALL_CHECKS: tuple[tuple[str, Check], ...] = (
    ("protocols_and_initial_state", check_protocols_and_initial_state),
    ("start_stop_is_idempotent", check_start_stop_is_idempotent),
    ("stop_before_start", check_stop_before_start),
    ("concurrent_stop_is_serialized", check_concurrent_stop_is_serialized),
    ("single_consumer_lease", check_event_stream_has_single_consumer_lease),
    ("text_turn_streams_and_completes", check_text_turn_streams_and_completes),
    ("follow_up_turns_do_not_interleave", check_follow_up_turns_do_not_interleave),
    ("failed_turn_is_structured_and_recovers", check_failed_turn_is_structured_and_recovers),
    ("steer_is_applied_to_active_turn", check_steer_is_applied_to_active_turn),
    ("abort_cancels_active_turn_and_continues", check_abort_cancels_active_turn_and_continues),
    ("stop_during_active_turn_aborts_and_closes", check_stop_during_active_turn_aborts_and_closes),
    ("portable_host_tool_is_invoked", check_portable_host_tool_is_invoked),
    ("portable_host_tool_error_emits_failed_event", check_portable_host_tool_error_emits_failed_event),
    ("approval_allow_path", check_approval_allow_path),
    ("approval_deny_path", check_approval_deny_path),
    ("approval_fails_closed_without_handler", check_approval_fails_closed_without_handler),
    ("approval_handler_exception_fails_closed", check_approval_handler_exception_fails_closed),
    ("abort_cancels_pending_approval", check_abort_cancels_pending_approval),
    ("user_input_request_receives_host_answer", check_user_input_request_receives_host_answer),
    ("user_input_fails_without_handler", check_user_input_fails_without_handler),
    ("abort_cancels_pending_user_input", check_abort_cancels_pending_user_input),
    ("checkpoint_resume_and_validation", check_checkpoint_resume_and_validation),
    ("delete_session_removes_saved_state", check_delete_session_removes_saved_state),
    ("model_discovery_and_selection", check_model_discovery_and_selection),
    ("operations_fail_loudly_when_unavailable", check_operations_fail_loudly_when_unavailable),
    ("pause_resume_suspends_and_continues", check_pause_resume_suspends_and_continues),
    ("abort_while_paused_ends_turn", check_abort_while_paused_ends_turn),
    ("stop_while_paused_finishes_cycle", check_stop_while_paused_finishes_cycle),
)


@dataclass(frozen=True, slots=True)
class ConformanceReport:
    """Summary of one ``run_conformance`` invocation."""

    passed: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]

    @property
    def ok(self) -> bool:
        return not self.failed


async def run_conformance(
    profile: ConformanceProfile,
    checks: Sequence[tuple[str, Check]] = ALL_CHECKS,
    *,
    stop_on_failure: bool = False,
) -> ConformanceReport:
    """Run conformance checks sequentially and collect failures."""

    passed: list[str] = []
    failed: list[tuple[str, str]] = []
    for name, check in checks:
        try:
            await check(profile)
        except Exception as exc:
            failed.append((name, f"{type(exc).__name__}: {exc}"))
            if stop_on_failure:
                break
        else:
            passed.append(name)
    return ConformanceReport(passed=tuple(passed), failed=tuple(failed))


__all__ = ["ALL_CHECKS", "Check", "ConformanceReport", "run_conformance"]
