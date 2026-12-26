"""ACP ``session/request_permission`` handling through HarnessDeck approvals."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ..support.serialization import compact_json

if TYPE_CHECKING:
    from ..connection import AcpConnection


def _options(params: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = params.get("options")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return []
    options: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        option_id = item.get("optionId")
        kind = item.get("kind")
        if not isinstance(option_id, str) or not option_id or not isinstance(kind, str):
            continue
        options.append({"optionId": option_id, "kind": kind, "name": str(item.get("name") or "")})
    return options


def select_permission_option(
    options: Sequence[Mapping[str, Any]], *, approved: bool
) -> str | None:
    """Pick an option id; approved calls only select ``allow_once`` (fail closed otherwise)."""

    preferred = ("allow_once",) if approved else ("reject_once", "reject_always")
    for kind in preferred:
        for option in options:
            if option.get("kind") == kind and isinstance(option.get("optionId"), str):
                return str(option["optionId"])
    return None


def _selected(option_id: str | None) -> dict[str, Any]:
    if option_id is None:
        return {"outcome": {"outcome": "cancelled"}}
    return {"outcome": {"outcome": "selected", "optionId": option_id}}


def _cancelled() -> dict[str, Any]:
    return {"outcome": {"outcome": "cancelled"}}


def _approval_request_from_params(
    params: Mapping[str, Any],
) -> tuple[str, str, dict[str, Any], str]:
    tool_call = params.get("toolCall")
    tool = tool_call if isinstance(tool_call, Mapping) else {}
    raw_call_id = tool.get("toolCallId")
    call_id = raw_call_id if isinstance(raw_call_id, str) and raw_call_id else "acp-tool-call"
    raw_name = tool.get("name")
    raw_title = tool.get("title")
    title = raw_title if isinstance(raw_title, str) and raw_title.strip() else None
    name = raw_name if isinstance(raw_name, str) and raw_name.strip() else (title or "acp-tool")
    raw_input = tool.get("rawInput")
    if isinstance(raw_input, Mapping):
        arguments = {str(key): _json_safe_value(value) for key, value in raw_input.items()}
    elif raw_input is None:
        arguments = {}
    else:
        arguments = {"rawInput": _json_safe_value(raw_input)}
    kind = tool.get("kind")
    if isinstance(kind, str) and kind:
        arguments = {**arguments, "acp_kind": kind}
    reason = title or f"ACP tool {name} requires permission"
    return call_id, name, arguments, reason


def _json_safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_safe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe_value(item) for item in value]
    return compact_json(value)


async def handle_permission_request(
    connection: AcpConnection, params: Mapping[str, Any]
) -> dict[str, Any]:
    """Map one ACP permission request to the host ApprovalHandler."""

    options = _options(params)
    if not options:
        return _cancelled()
    call_id, tool_name, arguments, reason = _approval_request_from_params(params)
    try:
        response = await connection.harness.request_approval(
            tool_call_id=call_id,
            tool_name=tool_name,
            arguments=arguments,
            reason=reason,
        )
    except TurnAborted:
        return _cancelled()
    except Exception:
        return _selected(select_permission_option(options, approved=False))
    option_id = select_permission_option(options, approved=bool(response.approved))
    if response.approved and option_id is None:
        # No allow_once option: fail closed rather than granting a remembered approval.
        return _cancelled()
    return _selected(option_id)


__all__ = ["handle_permission_request", "select_permission_option"]
