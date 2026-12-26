"""Unit tests for ACP permission and elicitation mapping helpers."""

from __future__ import annotations

from typing import Any

from harnessdeck import UserInputResponse
from harnessdeck.harnesses.acp.interactions import (
    build_form_content,
    schema_to_questions,
    select_permission_option,
)

_OPTIONS = [
    {"optionId": "allow-once", "kind": "allow_once", "name": "Allow once"},
    {"optionId": "allow-always", "kind": "allow_always", "name": "Allow always"},
    {"optionId": "reject-once", "kind": "reject_once", "name": "Reject"},
    {"optionId": "reject-always", "kind": "reject_always", "name": "Reject always"},
]


def test_select_permission_option_prefers_one_operation_decisions() -> None:
    assert select_permission_option(_OPTIONS, approved=True) == "allow-once"
    assert select_permission_option(_OPTIONS, approved=False) == "reject-once"
    only_always = [
        {"optionId": "allow-always", "kind": "allow_always"},
        {"optionId": "reject-always", "kind": "reject_always"},
    ]
    assert select_permission_option(only_always, approved=True) is None
    assert select_permission_option(only_always, approved=False) == "reject-always"
    assert select_permission_option([], approved=False) is None


def test_schema_to_questions_maps_supported_property_types() -> None:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "color": {
                "type": "string",
                "title": "Which color?",
                "enum": ["blue", "green"],
            },
            "confirmed": {"type": "boolean", "description": "Confirm the change"},
            "tags": {
                "type": "array",
                "items": {"type": "string", "enum": ["a", "b"]},
            },
            "count": {"type": "integer"},
            "ignored": "not-a-mapping",
        },
    }
    questions, properties = schema_to_questions(schema)
    assert set(properties) == {"color", "confirmed", "tags", "count"}
    by_id = {item["id"]: item for item in questions}
    assert by_id["color"] == {
        "id": "color",
        "question": "Which color?",
        "options": [{"label": "blue"}, {"label": "green"}],
    }
    assert by_id["confirmed"]["question"] == "Confirm the change"
    assert by_id["confirmed"]["options"] == [{"label": "true"}, {"label": "false"}]
    assert by_id["tags"]["multiSelect"] is True
    assert by_id["tags"]["options"] == [{"label": "a"}, {"label": "b"}]
    assert by_id["count"]["question"] == "count"


def test_build_form_content_answers_by_id_title_and_types() -> None:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "color": {"type": "string", "title": "Which color?", "enum": ["blue", "green"]},
            "confirmed": {"type": "boolean", "title": "Confirm?"},
            "tags": {
                "type": "array",
                "items": {"type": "string", "enum": ["a", "b"]},
            },
            "count": {"type": "integer", "title": "How many?"},
            "ratio": {"type": "number", "title": "Ratio?"},
            "free": {"type": "string", "title": "Notes?"},
        },
        "required": ["color"],
    }
    questions, properties = schema_to_questions(schema)

    def response(**kwargs: Any) -> UserInputResponse:
        return UserInputResponse(request_id="input-1", **kwargs)

    assert build_form_content(
        schema,
        questions,
        properties,
        response(
            answers={
                "Which color?": "green",
                "confirmed": "yes",
                "tags": "a, b",
                "count": "3",
                "ratio": "1.5",
                "free": "  hello  ",
            }
        ),
    ) == {
        "color": "green",
        "confirmed": True,
        "tags": ["a", "b"],
        "count": 3,
        "ratio": 1.5,
        "free": "hello",
    }
    assert build_form_content(
        schema,
        questions,
        properties,
        response(answers={"color": "blue", "confirmed": "no", "ratio": "2.0"}),
    ) == {"color": "blue", "confirmed": False, "ratio": 2}
    assert build_form_content(
        schema, questions, properties, response(text="blue")
    ) == {"color": "blue"}
    assert build_form_content(schema, questions, properties, response()) is None
    assert build_form_content(
        schema, questions, properties, response(answers={"color": "purple"})
    ) is None
    assert build_form_content(
        schema, questions, properties, response(answers={"color": "blue", "count": "abc"})
    ) == {"color": "blue"}


def test_optional_properties_may_be_missing() -> None:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {"color": {"type": "string", "title": "Which color?"}},
    }
    questions, properties = schema_to_questions(schema)
    response = UserInputResponse(request_id="input-1", answers={"Which color?": "blue"})
    assert build_form_content(schema, questions, properties, response) == {"color": "blue"}
    assert build_form_content(
        schema, questions, properties, UserInputResponse(request_id="input-1")
    ) is None
