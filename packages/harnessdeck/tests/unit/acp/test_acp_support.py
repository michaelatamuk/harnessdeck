"""Unit tests for ACP support helpers, error classification, and tool mapping."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck import HarnessTurnError
from harnessdeck.harnesses.acp.streaming import classify_acp_error
from harnessdeck.harnesses.acp.streaming.tool_mapper import (
    extract_tool_error,
    extract_tool_result,
    normalize_tool_arguments,
    tool_call_id,
    tool_display_name,
)
from harnessdeck.harnesses.acp.streaming.turn_state import AcpTurnState
from harnessdeck.harnesses.acp.support import serialization
from harnessdeck.harnesses.acp.transport import AcpRpcError


def test_serialization_helpers() -> None:
    class Custom:
        def __str__(self) -> str:
            return "custom"

    assert serialization.json_safe({"a": (1, {2}), "b": Custom()}) == {
        "a": [1, [2]],
        "b": "custom",
    }
    assert serialization.compact_json({"b": 1, "a": "x"}) == '{"a":"x","b":1}'
    message = serialization.safe_error_message(
        "failed api_key=sk-supersecret123 and token: mytokenvalue"
    )
    assert "supersecret" not in message
    assert "mytokenvalue" not in message
    assert "[redacted]" in message
    long_message = serialization.safe_error_message("x" * 700)
    assert len(long_message) == 500
    assert long_message.endswith("...")


def test_classify_acp_error_maps_rpc_codes_and_messages() -> None:
    existing = HarnessTurnError("kept", code="kept", category="harness")
    assert classify_acp_error(existing) is existing

    auth_required = classify_acp_error(AcpRpcError(-32000, "Authentication required", {"a": 1}))
    assert (auth_required.code, auth_required.category) == ("acp_auth_required", "authentication")
    assert auth_required.details == {"rpc_code": -32000, "data": {"a": 1}}

    unavailable = classify_acp_error(
        AcpRpcError(-32002, "Resource not found", {"sessionId": "s"})
    )
    assert (unavailable.code, unavailable.category) == (
        "acp_session_unavailable",
        "checkpoint",
    )

    unsupported = classify_acp_error(AcpRpcError(-32601, "method not found"))
    assert (unsupported.code, unsupported.category) == ("acp_unsupported", "protocol")

    invalid = classify_acp_error(AcpRpcError(-32602, "invalid params"))
    assert (invalid.code, invalid.category) == ("acp_invalid_params", "protocol")

    cancelled = classify_acp_error(AcpRpcError(-32800, "request cancelled"))
    assert (cancelled.code, cancelled.category) == ("acp_cancelled", "harness")

    timeout = classify_acp_error(AcpRpcError(-32001, "timed out"))
    assert (timeout.code, timeout.retryable) == ("acp_timeout", True)


@pytest.mark.parametrize(
    ("message", "code", "category", "retryable"),
    [
        ("401 Unauthorized: Incorrect API key", "acp_auth_error", "authentication", False),
        ("Rate limit exceeded (429)", "acp_rate_limited", "rate_limit", True),
        ("503 Service Unavailable", "acp_provider_unavailable", "provider", True),
        ("provider failure while streaming", "acp_provider_unavailable", "provider", True),
        ("request timed out", "acp_timeout", "harness", True),
        ("something else broke", "acp_error", "harness", False),
    ],
)
def test_classify_acp_error_maps_messages(
    message: str, code: str, category: str, retryable: bool
) -> None:
    classified = classify_acp_error(RuntimeError(message))
    assert classified.code == code
    assert classified.category == category
    assert classified.retryable is retryable


def test_tool_argument_and_identity_helpers() -> None:
    assert normalize_tool_arguments({"a": 1, "nested": (2,)}) == {"a": 1, "nested": [2]}
    assert normalize_tool_arguments(None) == {}
    assert normalize_tool_arguments("text") == {"value": "text"}
    state = AcpTurnState(session_id="s")
    assert tool_call_id({}) == "acp-tool-call"
    assert tool_call_id({"toolCallId": "call-1"}) == "call-1"
    assert tool_display_name(state, {"name": "deploy", "title": "Deploy"}, "call-1") == "deploy"
    assert tool_display_name(state, {"title": "Deploy title"}, "call-1") == "Deploy title"
    state.tool_names["call-1"] = "existing"
    assert tool_display_name(state, {"title": "Other"}, "call-1") == "existing"
    assert tool_display_name(state, {}, "call-2") == "acp-tool"


def test_extract_tool_result_and_error() -> None:
    assert extract_tool_result({}) is None
    assert extract_tool_result({"rawOutput": {"ok": True}, "content": []}) == {"ok": True}
    text_update: dict[str, Any] = {
        "content": [
            {"type": "content", "content": {"type": "text", "text": "hello "}},
            {"type": "content", "content": {"type": "text", "text": "world"}},
        ]
    }
    assert extract_tool_result(text_update) == "hello world"
    mixed_update: dict[str, Any] = {
        "content": [
            {"type": "content", "content": {"type": "text", "text": "note"}},
            {"type": "diff", "path": "/a.py", "oldText": "a", "newText": "b"},
            {"type": "terminal", "terminalId": "t1"},
            {"type": "session", "sessionId": "s1"},
        ]
    }
    assert extract_tool_result(mixed_update) == [
        {"type": "text", "text": "note"},
        {"type": "diff", "path": "/a.py", "oldText": "a", "newText": "b"},
        {"type": "terminal", "terminalId": "t1"},
        {"type": "session", "sessionId": "s1"},
    ]
    assert extract_tool_error(text_update) == "hello world"
    assert extract_tool_error({"title": "Failed title"}) == "Failed title"
    assert extract_tool_error({}) == "ACP tool call failed"
    secret_error = {
        "content": [
            {"type": "content", "content": {"type": "text", "text": "api_key=sk-supersecret123"}}
        ]
    }
    assert "supersecret" not in extract_tool_error(secret_error)
