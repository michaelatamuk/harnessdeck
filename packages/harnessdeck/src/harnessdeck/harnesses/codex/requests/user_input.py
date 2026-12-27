"""Map Codex ``item/tool/requestUserInput`` requests to host user input."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.errors.system.state_error import StateError
from ....core.interactions.user_inputs.user_input_response import UserInputResponse
from ..app_server.rpc import CodexRpcError

if TYPE_CHECKING:
    from ..connection import CodexConnection

REQUEST_USER_INPUT = "item/tool/requestUserInput"


class CodexUserInputBridge:
    """Bridge Codex structured questions to ``HarnessContext.user_inputs``."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def handle(self, params: Mapping[str, Any]) -> dict[str, Any]:
        binding = self._connection.active_binding
        if binding is None:
            raise CodexRpcError(-32000, "no active codex turn")
        question_list = _questions(params.get("questions"))
        prompt = _prompt(question_list)
        metadata = {
            "thread_id": params.get("threadId"),
            "turn_id": params.get("turnId"),
            "item_id": params.get("itemId"),
            "is_blocking": bool(params.get("isBlocking", True)),
        }
        try:
            response = await self._connection.harness.request_user_input(
                prompt=prompt,
                questions=tuple(question_list),
                metadata=metadata,
            )
        except TurnAborted:
            return {"answers": {}}
        except HarnessTurnError as exc:
            await self._connection.fail_active_turn(exc, turn_id=params.get("turnId"))
            return {"answers": {}}
        except StateError as exc:
            raise CodexRpcError(-32000, str(exc)) from None
        return {"answers": build_protocol_answers(question_list, response)}


def build_protocol_answers(
    questions: Sequence[Mapping[str, Any]], response: UserInputResponse
) -> dict[str, dict[str, list[str]]]:
    """Map host answers keyed by id or question text to Codex question ids."""

    answers: dict[str, dict[str, list[str]]] = {}
    for index, question in enumerate(questions):
        question_id = str(question.get("id") or f"q{index + 1}")
        text = question.get("question")
        value: str | None = None
        if question_id in response.answers:
            value = response.answers[question_id]
        elif isinstance(text, str) and text in response.answers:
            value = response.answers[text]
        elif response.text is not None and index == 0:
            value = response.text
        if value is not None:
            answers[question_id] = {"answers": [str(value)]}
    if not answers and response.text is not None:
        first_id = str(questions[0].get("id")) if questions and questions[0].get("id") else "answer"
        answers[first_id] = {"answers": [response.text]}
    return answers


def _questions(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return []
    return [dict(item) for item in raw if isinstance(item, Mapping)]


def _prompt(questions: Sequence[Mapping[str, Any]]) -> str:
    for question in questions:
        text = question.get("question") or question.get("header")
        if isinstance(text, str) and text.strip():
            return text.strip()
    return "Codex requested user input"


__all__ = ["REQUEST_USER_INPUT", "CodexUserInputBridge", "build_protocol_answers"]
