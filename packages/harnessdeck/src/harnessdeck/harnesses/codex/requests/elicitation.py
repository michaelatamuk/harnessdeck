"""Map Codex MCP elicitation requests to host approvals or user input."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.errors.system.state_error import StateError
from ....core.interactions.user_inputs.user_input_response import UserInputResponse
from ..app_server.rpc import CodexRpcError
from ..support.serialization import json_safe

if TYPE_CHECKING:
    from ..connection import CodexConnection

MCP_ELICITATION = "mcpServer/elicitation/request"
_FORM_MODES = frozenset({"form", "openai/form", "openaiForm"})
_URL_MODE = "url"


class CodexElicitationBridge:
    """Handle MCP elicitation requests, failing closed on unsupported modes."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def handle(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self._connection.active_binding is None:
            raise CodexRpcError(-32000, "no active codex turn")
        mode = params.get("mode")
        if mode == _URL_MODE:
            return await self._url(params)
        if isinstance(mode, str) and mode in _FORM_MODES:
            return await self._form(mode, params)
        return {"action": "decline", "content": None}

    async def _url(self, params: Mapping[str, Any]) -> dict[str, Any]:
        arguments: dict[str, Any] = {
            "server_name": params.get("serverName"),
            "mode": _URL_MODE,
        }
        for key, source in (("message", "message"), ("url", "url"), ("elicitation_id", "elicitationId")):
            if params.get(source) is not None:
                arguments[key] = json_safe(params[source])
        try:
            response = await self._connection.harness.request_approval(
                tool_call_id=f"mcp-url-{uuid.uuid4().hex[:12]}",
                tool_name="mcp_elicitation",
                arguments=arguments,
                reason=str(params.get("message") or "MCP server requests opening a URL"),
            )
        except TurnAborted:
            return {"action": "cancel", "content": None}
        if response.approved:
            return {"action": "accept", "content": None}
        return {"action": "decline", "content": None}

    async def _form(self, mode: str, params: Mapping[str, Any]) -> dict[str, Any]:
        schema = params.get("requestedSchema")
        if not isinstance(schema, Mapping):
            return {"action": "decline", "content": None}
        properties = schema.get("properties")
        if not isinstance(properties, Mapping) or not properties:
            return {"action": "decline", "content": None}
        questions = _build_questions(properties)
        metadata = {
            "thread_id": params.get("threadId"),
            "turn_id": params.get("turnId"),
            "server_name": params.get("serverName"),
            "elicitation_mode": mode,
        }
        try:
            response = await self._connection.harness.request_user_input(
                prompt=str(params.get("message") or "MCP server requests input"),
                questions=tuple(questions),
                metadata=metadata,
            )
        except TurnAborted:
            return {"action": "cancel", "content": None}
        except HarnessTurnError:
            return {"action": "decline", "content": None}
        except StateError as exc:
            raise CodexRpcError(-32000, str(exc)) from None
        content = _build_content(properties, schema.get("required"), questions, response)
        if content is None:
            return {"action": "decline", "content": None}
        return {"action": "accept", "content": content}


def _build_questions(properties: Mapping[str, Any]) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    for name, raw_schema in properties.items():
        prop = raw_schema if isinstance(raw_schema, Mapping) else {}
        title = prop.get("title") if isinstance(prop.get("title"), str) else None
        description = prop.get("description") if isinstance(prop.get("description"), str) else None
        prop_type = prop.get("type")
        question: dict[str, Any] = {
            "id": str(name),
            "header": title or str(name),
            "question": description or title or str(name),
            "schema_type": prop_type if isinstance(prop_type, str) else "string",
        }
        if prop.get("default") is not None:
            question["default"] = json_safe(prop["default"])
        if prop_type == "boolean":
            question["options"] = [
                {"label": "true", "value": True},
                {"label": "false", "value": False},
            ]
        options = _enum_options(prop)
        if options:
            question["options"] = options
        questions.append(question)
    return questions


def _enum_options(prop: Mapping[str, Any]) -> list[dict[str, Any]]:
    values: list[Any] = []
    raw_enum = prop.get("enum")
    if isinstance(raw_enum, list):
        values = raw_enum
    elif isinstance(prop.get("oneOf"), list):
        values = [item.get("const") for item in prop["oneOf"] if isinstance(item, Mapping)]
    elif isinstance(prop.get("anyOf"), list):
        values = [item.get("const") for item in prop["anyOf"] if isinstance(item, Mapping)]
    elif isinstance(prop.get("items"), Mapping):
        raw_items = prop["items"]
        if isinstance(raw_items.get("enum"), list):
            values = raw_items["enum"]
        elif isinstance(raw_items.get("anyOf"), list):
            values = [
                item.get("const")
                for item in raw_items["anyOf"]
                if isinstance(item, Mapping)
            ]
    return [
        {"label": str(value), "value": value}
        for value in values
        if isinstance(value, (str, int, float, bool))
    ]


def _build_content(
    properties: Mapping[str, Any],
    raw_required: Any,
    questions: Sequence[Mapping[str, Any]],
    response: UserInputResponse,
) -> dict[str, Any] | None:
    required = set(raw_required) if isinstance(raw_required, list) else set()
    content: dict[str, Any] = {}
    question_by_id = {str(question["id"]): question for question in questions}
    for index, (name, raw_schema) in enumerate(properties.items()):
        prop = raw_schema if isinstance(raw_schema, Mapping) else {}
        question = question_by_id[str(name)]
        answer: Any = None
        if str(name) in response.answers:
            answer = response.answers[str(name)]
        elif question["question"] in response.answers:
            answer = response.answers[question["question"]]
        elif str(question["header"]) in response.answers:
            answer = response.answers[str(question["header"])]
        elif response.text is not None and index == 0:
            answer = response.text
        elif prop.get("default") is not None:
            answer = prop["default"]
        if answer is None:
            if str(name) in required:
                return None
            continue
        ok, coerced = _coerce(answer, prop)
        if not ok:
            return None
        content[str(name)] = coerced
    return content


def _coerce(value: Any, schema: Mapping[str, Any]) -> tuple[bool, Any]:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "string")
    if kind in {None, "string"}:
        if isinstance(value, str):
            return True, value
        if isinstance(value, (bool, int, float)):
            return True, str(value)
        return True, json.dumps(json_safe(value), ensure_ascii=False)
    if kind == "boolean":
        if isinstance(value, bool):
            return True, value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1", "yes", "on"}:
                return True, True
            if lowered in {"false", "0", "no", "off"}:
                return True, False
        return False, None
    if kind == "integer":
        if isinstance(value, bool):
            return False, None
        if isinstance(value, int):
            return True, value
        try:
            return True, int(float(str(value).strip()))
        except (TypeError, ValueError):
            return False, None
    if kind == "number":
        if isinstance(value, bool):
            return False, None
        if isinstance(value, (int, float)):
            return True, float(value)
        try:
            return True, float(str(value).strip())
        except (TypeError, ValueError):
            return False, None
    if kind == "array":
        items: list[Any]
        if isinstance(value, list):
            items = list(value)
        elif isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError:
                    return False, None
                if not isinstance(parsed, list):
                    return False, None
                items = parsed
            else:
                items = [part.strip() for part in stripped.split(",") if part.strip()]
        else:
            items = [value]
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            coerced_items: list[Any] = []
            for item in items:
                ok, coerced = _coerce(item, item_schema)
                if not ok:
                    return False, None
                coerced_items.append(coerced)
            return True, coerced_items
        return True, items
    return True, value


__all__ = ["MCP_ELICITATION", "CodexElicitationBridge"]
