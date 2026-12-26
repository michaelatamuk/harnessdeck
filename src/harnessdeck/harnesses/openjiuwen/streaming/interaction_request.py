"""Normalized view of one openJiuwen interaction frame."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..support.serialization import parse_tool_args

APPROVAL_INTERRUPT_KINDS = frozenset(
    {
        "",
        "permission",
        "confirm",
        "team_tool_approval",
        "skill_authorization",
        "skill_evolution_approval",
    }
)
ASK_USER_INTERRUPT_KIND = "ask_user"


@dataclass(frozen=True, slots=True)
class OpenJiuwenInteractionRequest:
    """One pending openJiuwen interrupt, normalized for host interaction routing."""

    interrupt_id: str
    kind: str = ""
    owner: str | None = None
    message: str = ""
    tool_name: str | None = None
    tool_call_id: str | None = None
    tool_args: Any = None
    questions: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)

    @property
    def is_approval(self) -> bool:
        return self.kind in APPROVAL_INTERRUPT_KINDS

    @property
    def is_ask_user(self) -> bool:
        return self.kind == ASK_USER_INTERRUPT_KIND

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> OpenJiuwenInteractionRequest | None:
        interrupt_id = value.get("interrupt_id")
        if not isinstance(interrupt_id, str) or not interrupt_id:
            return None
        metadata = value.get("metadata")
        metadata_map = metadata if isinstance(metadata, Mapping) else {}
        raw_kind = value.get("interrupt_kind") or metadata_map.get("interrupt_kind") or ""
        raw_questions = value.get("questions")
        if raw_questions is None:
            raw_questions = metadata_map.get("questions")
        questions: tuple[Mapping[str, Any], ...] = ()
        if isinstance(raw_questions, list):
            questions = tuple(dict(item) for item in raw_questions if isinstance(item, Mapping))
        raw_args = value.get("tool_args")
        tool_args = parse_tool_args(raw_args) if isinstance(raw_args, str) else raw_args

        def optional_str(key: str) -> str | None:
            raw = value.get(key)
            return raw if isinstance(raw, str) and raw else None

        return cls(
            interrupt_id=interrupt_id,
            kind=str(raw_kind),
            owner=optional_str("interrupt_owner"),
            message=str(value.get("message") or ""),
            tool_name=optional_str("tool_name"),
            tool_call_id=optional_str("tool_call_id"),
            tool_args=tool_args,
            questions=questions,
        )


__all__ = [
    "APPROVAL_INTERRUPT_KINDS",
    "ASK_USER_INTERRUPT_KIND",
    "OpenJiuwenInteractionRequest",
]
