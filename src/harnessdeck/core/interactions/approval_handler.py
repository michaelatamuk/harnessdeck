"""``ApprovalHandler`` declaration."""

from collections.abc import Awaitable
from typing import Protocol, runtime_checkable

from .approval_request import ApprovalRequest
from .approval_response import ApprovalResponse


@runtime_checkable
class ApprovalHandler(Protocol):
    """Async callback that decides whether a tool call may proceed."""

    def __call__(self, request: ApprovalRequest) -> Awaitable[ApprovalResponse]: ...
