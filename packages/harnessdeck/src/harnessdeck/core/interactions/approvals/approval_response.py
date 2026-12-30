"""``ApprovalResponse`` declaration."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ApprovalResponse:
    """The host's answer to an ``ApprovalRequest``."""

    request_id: str
    approved: bool
    reason: str | None = None
    remember: bool = False
