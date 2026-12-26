"""Unit tests for openJiuwen structured-output schema validation and capture."""

from __future__ import annotations

import pytest

pytest.importorskip("jsonschema")

from harnessdeck.core import ConfigurationError
from harnessdeck.harnesses.openjiuwen.structured_output import (
    OpenJiuwenStructuredOutputCapture,
)

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "integer"}},
    "required": ["answer"],
    "additionalProperties": False,
}


def test_capture_validates_and_resets_submissions() -> None:
    capture = OpenJiuwenStructuredOutputCapture(SCHEMA)
    assert capture.tool_name == "structured_output"
    assert capture.captured is None
    assert capture.submit({"answer": 42}) == {"accepted": True}
    assert capture.captured == {"answer": 42}
    capture.reset()
    assert capture.captured is None


def test_capture_rejects_schema_violations_with_path() -> None:
    capture = OpenJiuwenStructuredOutputCapture(SCHEMA)
    with pytest.raises(ValueError, match="answer"):
        capture.submit({"answer": "wrong"})
    with pytest.raises(ValueError, match="answer"):
        capture.submit({"answer": True})
    with pytest.raises(ValueError, match="Additional properties"):
        capture.submit({"answer": 42, "extra": 1})
    assert capture.captured is None


def test_capture_rejects_invalid_schema() -> None:
    with pytest.raises(ConfigurationError, match="output_schema"):
        OpenJiuwenStructuredOutputCapture({"type": "not-a-json-type"})
