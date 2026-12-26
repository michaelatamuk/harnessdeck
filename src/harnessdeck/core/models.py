"""Adapter-independent value objects."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, TypeAlias

from .enums import Capability, DeliveryMode, HostCapability, ResumePolicy, TurnStatus
from .interactions import ApprovalHandler

PROTOCOL_VERSION = "0.1"

JsonValue: TypeAlias = (
    str | int | float | bool | list["JsonValue"] | dict[str, "JsonValue"] | None
)


@dataclass(frozen=True, slots=True)
class HarnessInfo:
    """Static identity and capability declaration of a harness adapter."""

    name: str
    version: str
    description: str = ""
    protocol_version: str = PROTOCOL_VERSION
    capabilities: frozenset[Capability] = field(default_factory=frozenset)
    required_host_capabilities: frozenset[HostCapability] = field(default_factory=frozenset)
    optional_host_capabilities: frozenset[HostCapability] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("harness name must not be empty")
        if not self.version.strip():
            raise ValueError("harness version must not be empty")
        object.__setattr__(self, "capabilities", frozenset(self.capabilities))
        object.__setattr__(
            self, "required_host_capabilities", frozenset(self.required_host_capabilities)
        )
        object.__setattr__(
            self, "optional_host_capabilities", frozenset(self.optional_host_capabilities)
        )
        overlap = self.required_host_capabilities & self.optional_host_capabilities
        if overlap:
            names = ", ".join(sorted(item.value for item in overlap))
            raise ValueError(f"host capabilities cannot be both required and optional: {names}")

    def supports(self, capability: Capability) -> bool:
        """Return whether the adapter advertises ``capability``."""

        return capability in self.capabilities


@dataclass(frozen=True, slots=True)
class HarnessInput:
    """One user or host input accepted by a harness."""

    content: JsonValue
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def text(self) -> str:
        """Return text content, or a compact JSON rendering for non-text content."""

        if isinstance(self.content, str):
            return self.content
        import json

        return json.dumps(self.content, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class SendReceipt:
    """Acknowledgement that an input was accepted, not that its turn finished."""

    message_id: str
    turn_id: str
    accepted_mode: DeliveryMode


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """Opaque, versioned resume token for one native harness session.

    Only the harness adapter that created a checkpoint may interpret ``data``.
    Hosts may store and pass it back, but must never inspect it to emulate a
    session.
    """

    harness: str
    harness_version: str
    agent_id: str
    host_session_id: str
    native_session_id: str | None
    sequence: int
    schema_version: str = "1"
    data: Mapping[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if not self.harness.strip():
            raise ValueError("checkpoint harness must not be empty")
        if not self.agent_id.strip():
            raise ValueError("checkpoint agent_id must not be empty")
        if not self.host_session_id.strip():
            raise ValueError("checkpoint host_session_id must not be empty")
        if self.sequence < 1:
            raise ValueError("checkpoint sequence must be positive")


@dataclass(frozen=True, slots=True)
class HarnessContext:
    """Host-supplied environment for one harness lifecycle."""

    agent_name: str = "agent"
    agent_id: str = "agent"
    host_session_id: str = "session"
    workspace: str | None = None
    instructions: str = ""
    env: Mapping[str, str] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    checkpoint: Checkpoint | None = None
    resume_policy: ResumePolicy = ResumePolicy.NEW
    approvals: ApprovalHandler | None = None

    def __post_init__(self) -> None:
        if not self.agent_id.strip():
            raise ValueError("agent_id must not be empty")
        if not self.host_session_id.strip():
            raise ValueError("host_session_id must not be empty")
        for key, value in self.env.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise TypeError("env must map strings to strings")

    @property
    def host_capabilities(self) -> frozenset[HostCapability]:
        """Host services available for this cycle, derived from supplied handlers."""

        capabilities: set[HostCapability] = set()
        if self.approvals is not None:
            capabilities.add(HostCapability.TOOL_APPROVAL)
        return frozenset(capabilities)


@dataclass(frozen=True, slots=True)
class Usage:
    """Token and optional cost accounting for one turn."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_micros: int = 0
    currency: str | None = None

    def __post_init__(self) -> None:
        if self.total_tokens == 0 and (self.input_tokens or self.output_tokens):
            object.__setattr__(self, "total_tokens", self.input_tokens + self.output_tokens)


@dataclass(frozen=True, slots=True)
class TurnError:
    """Safe, structured error attached to a failed turn."""

    message: str
    code: str = "harness_error"
    category: str = "harness"
    retryable: bool = False
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TurnResult:
    """Terminal outcome of one turn."""

    status: TurnStatus
    final_text: str | None = None
    structured_output: Mapping[str, Any] | None = None
    usage: Usage = field(default_factory=Usage)
    finish_reason: str | None = None
    error: TurnError | None = None
    duration_ms: int | None = None
    messages: tuple[Mapping[str, Any], ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ModelOption:
    """A model a harness adapter can run, optionally with supported reasoning efforts."""

    id: str
    display_name: str | None = None
    efforts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("model id must not be empty")
        object.__setattr__(self, "efforts", tuple(self.efforts))


@dataclass(frozen=True, slots=True)
class ModelSelection:
    """Model and/or reasoning effort to apply to subsequent turns."""

    model: str | None = None
    effort: str | None = None

    def __post_init__(self) -> None:
        if self.model is None and self.effort is None:
            raise ValueError("model selection must set a model, an effort, or both")
        for name in ("model", "effort"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} must be a non-empty string when provided")


def new_context(
    *,
    agent_name: str = "agent",
    agent_id: str | None = None,
    host_session_id: str | None = None,
    workspace: str | None = None,
) -> HarnessContext:
    """Create a context with generated identifiers (small test/CLI helper)."""

    import uuid

    return HarnessContext(
        agent_name=agent_name,
        agent_id=agent_id or f"{agent_name}-{uuid.uuid4().hex[:8]}",
        host_session_id=host_session_id or uuid.uuid4().hex,
        workspace=workspace,
    )


__all__ = [
    "PROTOCOL_VERSION",
    "Checkpoint",
    "HarnessContext",
    "HarnessInfo",
    "HarnessInput",
    "JsonValue",
    "ModelOption",
    "ModelSelection",
    "SendReceipt",
    "TurnError",
    "TurnResult",
    "Usage",
    "new_context",
]
