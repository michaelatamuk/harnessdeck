"""ACP ``elicitation/create`` form handling through HarnessDeck user input."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.interactions.user_inputs.user_input_response import UserInputResponse
from ..support.serialization import json_safe
from ..transport.rpc import AcpRpcError

if TYPE_CHECKING:
    from ..connection import AcpConnection


def schema_to_questions(
    requested_schema: Mapping[str, Any] | None,
) -> tuple[list[dict[str, Any]], dict[str, Mapping[str, Any]]]:
    """Translate a flat ACP form schema into portable user-input questions."""

    schema = requested_schema if isinstance(requested_schema, Mapping) else {}
    raw_properties = schema.get("properties")
    properties: dict[str, Mapping[str, Any]] = {}
    if isinstance(raw_properties, Mapping):
        for name, prop in raw_properties.items():
            if isinstance(prop, Mapping):
                properties[str(name)] = prop
    questions: list[dict[str, Any]] = []
    for name, prop in properties.items():
        title = prop.get("title")
        description = prop.get("description")
        question: dict[str, Any] = {
            "id": name,
            "question": str(title or description or name),
        }
        enum = prop.get("enum")
        if isinstance(enum, list) and enum:
            question["options"] = [{"label": _option_label(value)} for value in enum]
        elif prop.get("type") == "array":
            items = prop.get("items")
            item_enum = items.get("enum") if isinstance(items, Mapping) else None
            if isinstance(item_enum, list) and item_enum:
                question["options"] = [{"label": _option_label(value)} for value in item_enum]
                question["multiSelect"] = True
        elif prop.get("type") == "boolean":
            question["options"] = [{"label": "true"}, {"label": "false"}]
        questions.append(question)
    return questions, properties


def _option_label(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def build_form_content(
    requested_schema: Mapping[str, Any] | None,
    questions: list[dict[str, Any]],
    properties: Mapping[str, Mapping[str, Any]],
    response: UserInputResponse,
) -> dict[str, Any] | None:
    """Map host answers back to a schema-shaped elicitation content object."""

    schema = requested_schema if isinstance(requested_schema, Mapping) else {}
    answers = dict(response.answers or {})
    host_text = response.text
    content: dict[str, Any] = {}
    for index, question in enumerate(questions):
        name = str(question["id"])
        prop = properties.get(name, {})
        raw: Any = None
        if name in answers:
            raw = answers[name]
        elif question["question"] in answers:
            raw = answers[question["question"]]
        elif index == 0 and host_text is not None:
            raw = host_text
        elif index == 0 and isinstance(answers.get(str(schema.get("title") or "")), str):
            raw = answers.get(str(schema.get("title") or ""))
        if raw is None:
            continue
        value = _coerce_value(prop, raw)
        if value is None:
            continue
        content[name] = value
    if not content:
        return None
    required = schema.get("required")
    if isinstance(required, list):
        for key in required:
            if isinstance(key, str) and key not in content:
                return None
    return content


def _coerce_value(prop: Mapping[str, Any], raw: Any) -> Any:
    text = str(raw).strip()
    if not text:
        return None
    enum = prop.get("enum")
    if isinstance(enum, list) and enum:
        for allowed in enum:
            if _option_label(allowed) == text:
                return allowed
        return None
    prop_type = prop.get("type")
    if prop_type == "boolean":
        lowered = text.lower()
        if lowered in {"true", "yes", "1"}:
            return True
        if lowered in {"false", "no", "0"}:
            return False
        return None
    if prop_type == "integer":
        try:
            return int(text)
        except ValueError:
            return None
    if prop_type == "number":
        try:
            number = float(text)
        except ValueError:
            return None
        return int(number) if number.is_integer() else number
    if prop_type == "array":
        items = prop.get("items")
        item_schema = items if isinstance(items, Mapping) else {}
        item_enum = item_schema.get("enum")
        parts = [part.strip() for part in text.split(",") if part.strip()]
        values: list[Any] = []
        for part in parts:
            if isinstance(item_enum, list) and item_enum:
                matched = next((v for v in item_enum if _option_label(v) == part), None)
                if matched is None:
                    return None
                values.append(matched)
            else:
                converted = _coerce_value(item_schema, part)
                if converted is None:
                    return None
                values.append(converted)
        return values or None
    return text


async def handle_elicitation_request(
    connection: AcpConnection, params: Mapping[str, Any]
) -> dict[str, Any]:
    """Map one ACP form elicitation to the host UserInputHandler."""

    mode = params.get("mode")
    if mode != "form":
        raise AcpRpcError(-32602, f"unsupported ACP elicitation mode: {mode!r}")
    if not connection.user_inputs_enabled:
        error = HarnessTurnError(
            "no user-input handler is configured",
            code="user_input_unavailable",
            category="interaction",
        )
        connection.record_turn_fatal_error(error)
        raise AcpRpcError(-32602, "ACP elicitation is not supported by this client")
    raw_message = params.get("message")
    message = (
        raw_message
        if isinstance(raw_message, str) and raw_message.strip()
        else "ACP agent requested user input"
    )
    requested_schema = params.get("requestedSchema")
    schema = requested_schema if isinstance(requested_schema, Mapping) else {}
    questions, properties = schema_to_questions(schema)
    metadata: dict[str, Any] = {"source": "acp", "mode": "form"}
    session_id = params.get("sessionId")
    if isinstance(session_id, str) and session_id:
        metadata["session_id"] = session_id
    tool_call_id = params.get("toolCallId")
    if isinstance(tool_call_id, str) and tool_call_id:
        metadata["tool_call_id"] = tool_call_id
    try:
        response = await connection.harness.request_user_input(
            prompt=message,
            questions=tuple(questions),
            metadata=metadata,
        )
    except TurnAborted:
        return {"action": "cancel"}
    except HarnessTurnError as exc:
        connection.record_turn_fatal_error(exc)
        return {"action": "cancel"}
    except Exception:
        error = HarnessTurnError(
            "user-input handler failed",
            code="user_input_handler_failed",
            category="interaction",
        )
        connection.record_turn_fatal_error(error)
        return {"action": "cancel"}
    content = build_form_content(schema, questions, properties, response)
    if content is None:
        return {"action": "decline"}
    return {"action": "accept", "content": json_safe(content)}


__all__ = [
    "build_form_content",
    "handle_elicitation_request",
    "schema_to_questions",
]
