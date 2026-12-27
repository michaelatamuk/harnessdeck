"""Unit tests for DeepSeek support helpers, SDK loading, and error classification."""

from __future__ import annotations

from typing import Any

import pytest

import harnessdeck.harnesses.deepseek.support.sdk as sdk_module
from harnessdeck import ConfigurationError, HarnessTurnError
from harnessdeck.harnesses.deepseek.streaming.error_classifier import (
    classify_deepseek_error,
    classify_deepseek_turn_error,
)
from harnessdeck.harnesses.deepseek.support import serialization
from harnessdeck.harnesses.deepseek.support.sdk import load_deepseek_sdk, reset_sdk_cache


class _FakeSdkProtocolError(Exception):
    pass


class _FakeTransportClosedError(Exception):
    pass


class _FakeJsonRpcError(Exception):
    def __init__(self, code: int | None, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


_FAKE_SDK = {
    "SdkProtocolError": _FakeSdkProtocolError,
    "TransportClosedError": _FakeTransportClosedError,
    "JsonRpcError": _FakeJsonRpcError,
}


@pytest.fixture(autouse=True)
def _reset_sdk_cache() -> Any:
    reset_sdk_cache()
    yield
    reset_sdk_cache()


# ---------------------------------------------------------------------------
# Serialization and redaction
# ---------------------------------------------------------------------------


def test_json_safe_normalizes_nested_values() -> None:
    class Custom:
        def __str__(self) -> str:
            return "custom"

    assert serialization.json_safe({"a": (1, {2}), "b": Custom()}) == {
        "a": [1, [2]],
        "b": "custom",
    }
    assert serialization.compact_json({"b": 1, "a": "x"}) == '{"a":"x","b":1}'


def test_safe_error_message_redacts_secrets_and_bounds_length() -> None:
    message = serialization.safe_error_message(
        "failed api_key=sk-supersecret123 and token: mytokenvalue sk-abcdefgh12345"
    )
    assert "supersecret" not in message
    assert "mytokenvalue" not in message
    assert "sk-abcdefgh12345" not in message
    assert "[redacted]" in message
    long_message = serialization.safe_error_message("x" * 700)
    assert len(long_message) == 500
    assert long_message.endswith("...")


# ---------------------------------------------------------------------------
# SDK loader
# ---------------------------------------------------------------------------


def test_load_deepseek_sdk_returns_pinned_public_surface() -> None:
    pytest.importorskip("deepseek_harness")
    sdk = load_deepseek_sdk()
    for name in (
        "DeepSeekHarness",
        "DeepSeekHarnessConfig",
        "HarnessClient",
        "HarnessConfig",
        "ApprovalRequestParams",
        "UserQuestionRequest",
        "UserQuestionAnswer",
        "UserQuestionAnswerItem",
        "HarnessError",
        "TransportClosedError",
        "SdkProtocolError",
        "JsonRpcError",
    ):
        assert name in sdk
    assert sdk["version"] == "0.3.0rc2"
    assert load_deepseek_sdk() is sdk
    reset_sdk_cache()
    assert load_deepseek_sdk() is not sdk


def test_load_deepseek_sdk_missing_package_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _missing(name: str) -> str:
        _ = name
        raise sdk_module.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(sdk_module.metadata, "version", _missing)
    with pytest.raises(ConfigurationError, match="optional extra"):
        load_deepseek_sdk()


def test_load_deepseek_sdk_version_mismatch_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sdk_module.metadata, "version", lambda _name: "9.9.9")
    with pytest.raises(ConfigurationError, match=r"0\.3\.0rc2"):
        load_deepseek_sdk()


# ---------------------------------------------------------------------------
# Error classification
# ---------------------------------------------------------------------------


def test_classify_deepseek_error_maps_sdk_failures() -> None:
    existing = HarnessTurnError("kept", code="kept", category="harness")
    assert classify_deepseek_error(existing, _FAKE_SDK) is existing

    protocol = classify_deepseek_error(_FakeSdkProtocolError("bad frame"), _FAKE_SDK)
    assert (protocol.code, protocol.category) == ("deepseek_protocol_error", "protocol")

    transport = classify_deepseek_error(_FakeTransportClosedError("closed"), _FAKE_SDK)
    assert (transport.code, transport.category) == ("deepseek_transport_error", "harness")

    timeout = classify_deepseek_error(TimeoutError("timed out"), _FAKE_SDK)
    assert (timeout.code, timeout.retryable) == ("deepseek_timeout", True)


@pytest.mark.parametrize(
    ("message", "code", "category", "retryable"),
    [
        ("session not found: abc", "deepseek_session_unavailable", "checkpoint", False),
        (
            "session missing, unreadable, incompatible, or occupied",
            "deepseek_session_unavailable",
            "checkpoint",
            False,
        ),
        ("401 Unauthorized: Incorrect API key provided", "deepseek_auth_error", "authentication", False),
        ("Rate limit reached (429)", "deepseek_rate_limited", "rate_limit", True),
        ("503 Service Unavailable", "deepseek_provider_unavailable", "provider", True),
        ("provider failure while streaming", "deepseek_provider_unavailable", "provider", True),
        ("request timed out waiting for runtime", "deepseek_timeout", "harness", True),
        ("something else broke", "deepseek_error", "harness", False),
    ],
)
def test_classify_deepseek_error_maps_messages(
    message: str, code: str, category: str, retryable: bool
) -> None:
    classified = classify_deepseek_error(RuntimeError(message), _FAKE_SDK)
    assert classified.code == code
    assert classified.category == category
    assert classified.retryable is retryable
    assert "sk-" not in classified.message


def test_classify_deepseek_error_preserves_rpc_code_and_json_safe_data() -> None:
    exc = _FakeJsonRpcError(-32000, "session not found: abc", {"sessionId": "abc"})
    classified = classify_deepseek_error(exc, _FAKE_SDK)
    assert classified.code == "deepseek_session_unavailable"
    assert classified.details == {
        "data": {"sessionId": "abc"},
        "rpc_code": -32000,
    }


def test_classify_deepseek_turn_error_uses_failure_reason() -> None:
    classified = classify_deepseek_turn_error(
        {"kind": "error", "error": {"message": "Rate limit reached (429)", "code": "rate_limit"}}
    )
    assert classified.code == "deepseek_rate_limited"
    assert classified.retryable is True
    assert classified.details["failure_code"] == "rate_limit"

    generic = classify_deepseek_turn_error({"kind": "error"})
    assert generic.code == "deepseek_error"
    assert generic.message == "deepseek turn failed"

    blank = classify_deepseek_turn_error({"error": {"message": "   "}})
    assert blank.code == "deepseek_error"
    assert blank.message == "deepseek turn failed"
