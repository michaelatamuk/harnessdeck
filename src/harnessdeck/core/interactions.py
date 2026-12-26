"""Request/response interactions initiated by a harness.

Interactions are deliberately separate from the observation event stream:
approvals and user questions block the harness adapter until the host answers them.
"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    """A request to approve one tool invocation."""

    request_id: str
    tool_call_id: str
    tool_name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    reason: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ApprovalResponse:
    """The host's answer to an ``ApprovalRequest``."""

    request_id: str
    approved: bool
    reason: str | None = None


@runtime_checkable
class ApprovalHandler(Protocol):
    """Async callback that decides whether a tool call may proceed."""

    def __call__(self, request: ApprovalRequest) -> Awaitable[ApprovalResponse]: ...


async def allow_all(request: ApprovalRequest) -> ApprovalResponse:
    """Approve every request. Useful for trusted local demos and tests."""

    return ApprovalResponse(request_id=request.request_id, approved=True, reason="allowed by policy")


async def deny_all(request: ApprovalRequest, reason: str = "denied by policy") -> ApprovalResponse:
    """Deny every request. Fails closed when used as a default handler."""

    return ApprovalResponse(request_id=request.request_id, approved=False, reason=reason)
