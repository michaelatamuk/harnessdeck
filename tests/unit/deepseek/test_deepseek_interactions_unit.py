"""Unit tests for DeepSeek user-question answer mapping."""

from __future__ import annotations

from typing import Any

from harnessdeck import UserInputResponse
from harnessdeck.harnesses.deepseek.interactions.user_questions import (
    build_user_question_answer,
)

_QUESTION: dict[str, Any] = {
    "id": "color",
    "question": "Which color do you pick?",
    "options": [{"label": "blue"}, {"label": "green"}],
}


def _response(**kwargs: Any) -> UserInputResponse:
    return UserInputResponse(request_id="input-1", **kwargs)


def test_answer_by_question_id_selects_matching_option() -> None:
    result = build_user_question_answer([_QUESTION], _response(answers={"color": "blue"}))
    assert result == {"answers": [{"id": "color", "selected": ["blue"]}]}


def test_answer_by_question_text_selects_matching_option() -> None:
    result = build_user_question_answer(
        [_QUESTION], _response(answers={"Which color do you pick?": "green"})
    )
    assert result == {"answers": [{"id": "color", "selected": ["green"]}]}


def test_answer_outside_options_becomes_custom_text() -> None:
    result = build_user_question_answer([_QUESTION], _response(answers={"color": "purple"}))
    assert result == {"answers": [{"id": "color", "selected": [], "custom": "purple"}]}


def test_free_text_response_answers_first_question() -> None:
    result = build_user_question_answer([_QUESTION], _response(text="blue"))
    assert result == {"answers": [{"id": "color", "selected": ["blue"]}]}


def test_multi_select_splits_labels_from_custom_text() -> None:
    question = {**_QUESTION, "multiSelect": True}
    result = build_user_question_answer(
        [question], _response(answers={"color": "blue, green, teal"})
    )
    assert result == {
        "answers": [{"id": "color", "selected": ["blue", "green"], "custom": "teal"}]
    }


def test_answers_cover_every_question_in_batch() -> None:
    questions = [
        _QUESTION,
        {
            "id": "size",
            "question": "Which size?",
            "options": [{"label": "small"}, {"label": "large"}],
        },
    ]
    result = build_user_question_answer(
        questions,
        _response(answers={"Which color do you pick?": "blue", "size": "large"}),
    )
    assert result == {
        "answers": [
            {"id": "color", "selected": ["blue"]},
            {"id": "size", "selected": ["large"]},
        ]
    }


def test_empty_host_response_is_cancelled() -> None:
    assert build_user_question_answer([_QUESTION], _response()) == {"cancelled": True}
