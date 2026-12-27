"""Reusable adapter conformance checks grouped by contract area."""

from .checkpoints import (
    check_checkpoint_resume_and_validation,
    check_delete_session_removes_saved_state,
)
from .interactions import (
    check_abort_cancels_pending_approval,
    check_abort_cancels_pending_user_input,
    check_approval_allow_path,
    check_approval_deny_path,
    check_approval_fails_closed_without_handler,
    check_approval_handler_exception_fails_closed,
    check_portable_host_tool_error_emits_failed_event,
    check_portable_host_tool_is_invoked,
    check_user_input_fails_without_handler,
    check_user_input_request_receives_host_answer,
)
from .lifecycle import (
    check_concurrent_stop_is_serialized,
    check_event_stream_has_single_consumer_lease,
    check_protocols_and_initial_state,
    check_start_stop_is_idempotent,
    check_stop_before_start,
)
from .models import check_model_discovery_and_selection
from .pause import (
    check_abort_while_paused_ends_turn,
    check_operations_fail_loudly_when_unavailable,
    check_pause_resume_suspends_and_continues,
    check_stop_while_paused_finishes_cycle,
)
from .turns import (
    check_abort_cancels_active_turn_and_continues,
    check_failed_turn_is_structured_and_recovers,
    check_follow_up_turns_do_not_interleave,
    check_steer_is_applied_to_active_turn,
    check_stop_during_active_turn_aborts_and_closes,
    check_text_turn_streams_and_completes,
)

__all__ = [
    "check_abort_cancels_active_turn_and_continues",
    "check_abort_cancels_pending_approval",
    "check_abort_cancels_pending_user_input",
    "check_abort_while_paused_ends_turn",
    "check_approval_allow_path",
    "check_approval_deny_path",
    "check_approval_fails_closed_without_handler",
    "check_approval_handler_exception_fails_closed",
    "check_checkpoint_resume_and_validation",
    "check_concurrent_stop_is_serialized",
    "check_delete_session_removes_saved_state",
    "check_event_stream_has_single_consumer_lease",
    "check_failed_turn_is_structured_and_recovers",
    "check_follow_up_turns_do_not_interleave",
    "check_model_discovery_and_selection",
    "check_operations_fail_loudly_when_unavailable",
    "check_pause_resume_suspends_and_continues",
    "check_portable_host_tool_error_emits_failed_event",
    "check_portable_host_tool_is_invoked",
    "check_protocols_and_initial_state",
    "check_start_stop_is_idempotent",
    "check_steer_is_applied_to_active_turn",
    "check_stop_before_start",
    "check_stop_during_active_turn_aborts_and_closes",
    "check_stop_while_paused_finishes_cycle",
    "check_text_turn_streams_and_completes",
    "check_user_input_fails_without_handler",
    "check_user_input_request_receives_host_answer",
]
