"""Map DeepSeek native user questions to HarnessDeck user input."""

from __future__ import annotations

import asyncio
import concurrent.futures
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ..support.serialization import json_safe

if TYPE_CHECKING:
    from ..connection import DeepSeekConnection


def make_user_question_handler(connection: DeepSeekConnection) -> Any:
    """Return the SDK ``on_user_question`` callback for this connection."""

    def handler(request: Any, cancelled: Any) -> dict[str, Any]:
        if connection.active_state is None:
            return {"cancelled": True}
        loop = connection.loop
        if loop is None:
            return {"cancelled": True}
        future = asyncio.run_coroutine_threadsafe(
            _ask_host(connection, request), loop
        )
        while True:
            try:
                return future.result(timeout=0.1)
            except concurrent.futures.TimeoutError:
                if cancelled is not None and cancelled.is_set():
                    future.cancel()
                    return {"cancelled": True}
            except Exception:
                return {"cancelled": True}

    return handler


async def _ask_host(connection: DeepSeekConnection, request: Any) -> dict[str, Any]:
    try:
        payload = request.model_dump(by_alias=True) if hasattr(request, "model_dump") else request
    except Exception:
        return {"cancelled": True}
    if not isinstance(payload, Mapping):
        return {"cancelled": True}
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, Sequence) or isinstance(raw_questions, (str, bytes)):
        return {"cancelled": True}
    questions = [dict(json_safe(item)) for item in raw_questions if isinstance(item, Mapping)]
    if not questions:
        return {"cancelled": True}
    prompt = str(questions[0].get("question") or "DeepSeek requested user input")
    metadata = {
        "request_id": payload.get("requestId"),
        "session_id": payload.get("sessionId"),
        "source": "deepseek",
    }
    try:
        response = await connection.harness.request_user_input(
            prompt=prompt,
            questions=tuple(questions),
            metadata=metadata,
        )
    except TurnAborted:
        return {"cancelled": True}
    except HarnessTurnError as exc:
        connection.record_turn_fatal_error(exc)
        return {"cancelled": True}
    except Exception:
        return {"cancelled": True}
    return build_user_question_answer(questions, response)


def build_user_question_answer(questions: Sequence[Mapping[str, Any]], response: Any) -> dict[str, Any]:
    """Map a host ``UserInputResponse`` to the SDK answer batch shape."""

    host_answers = dict(getattr(response, "answers", {}) or {})
    host_text = getattr(response, "text", None)
    if not host_answers and not host_text:
        return {"cancelled": True}
    answers: list[dict[str, Any]] = []
    for index, question in enumerate(questions):
        qid = str(question.get("id") or f"q{index + 1}")
        text = question.get("question")
        value: str | None = None
        if qid in host_answers:
            value = host_answers[qid]
        elif isinstance(text, str) and text in host_answers:
            value = host_answers[text]
        elif host_text is not None and index == 0:
            value = str(host_text)
        item: dict[str, Any] = {"id": qid, "selected": []}
        if value is not None:
            labels = _option_labels(question)
            if question.get("multiSelect") is True:
                selected: list[str] = []
                leftovers: list[str] = []
                for part in [part.strip() for part in str(value).split(",") if part.strip()]:
                    if part in labels:
                        selected.append(part)
                    else:
                        leftovers.append(part)
                item["selected"] = selected
                if leftovers:
                    item["custom"] = ", ".join(leftovers)
            elif labels and str(value) in labels:
                item["selected"] = [str(value)]
            else:
                item["custom"] = str(value)
        answers.append(item)
    return {"answers": answers}


def _option_labels(question: Mapping[str, Any]) -> set[str]:
    options = question.get("options")
    if not isinstance(options, list):
        return set()
    labels: set[str] = set()
    for option in options:
        if isinstance(option, Mapping):
            label = option.get("label")
            if isinstance(label, str) and label:
                labels.add(label)
    return labels


__all__ = ["build_user_question_answer", "make_user_question_handler"]
