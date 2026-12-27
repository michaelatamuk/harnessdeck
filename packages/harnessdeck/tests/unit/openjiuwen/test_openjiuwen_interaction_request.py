"""Unit tests for normalized openJiuwen interaction requests."""

from __future__ import annotations

from harnessdeck.harnesses.openjiuwen.streaming.interaction_request import (
    OpenJiuwenInteractionRequest,
)


def test_interaction_request_reads_top_level_questions() -> None:
    request = OpenJiuwenInteractionRequest.from_mapping(
        {
            "interrupt_id": "intr-1",
            "interrupt_kind": "ask_user",
            "message": "Need input",
            "tool_name": "ask_user",
            "tool_call_id": "call-1",
            "questions": [{"question": "Favorite color?"}],
        }
    )
    assert request is not None
    assert request.is_ask_user
    assert request.questions == ({"question": "Favorite color?"},)


def test_interaction_request_reads_questions_from_metadata() -> None:
    request = OpenJiuwenInteractionRequest.from_mapping(
        {
            "interrupt_id": "intr-2",
            "interrupt_kind": "ask_user",
            "message": "Need input",
            "metadata": {
                "questions": [{"question": "Favorite color?"}],
                "termination_reason": "tool_interrupt",
            },
        }
    )
    assert request is not None
    assert request.questions == ({"question": "Favorite color?"},)
    assert request.kind == "ask_user"
    assert request.is_approval is False


def test_interaction_request_keeps_approval_kinds_and_ignores_missing_ids() -> None:
    approval = OpenJiuwenInteractionRequest.from_mapping(
        {"interrupt_id": "intr-3", "interrupt_kind": "permission", "tool_call_id": "call-1"}
    )
    assert approval is not None and approval.is_approval
    assert OpenJiuwenInteractionRequest.from_mapping({"interrupt_kind": "permission"}) is None
