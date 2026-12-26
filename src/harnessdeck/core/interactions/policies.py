"""Built-in approval policies."""

from .approval_request import ApprovalRequest
from .approval_response import ApprovalResponse


async def allow_all(request: ApprovalRequest) -> ApprovalResponse:
    """Approve every request. Useful for trusted local demos and tests."""

    return ApprovalResponse(request_id=request.request_id, approved=True, reason="allowed by policy")


async def deny_all(request: ApprovalRequest, reason: str = "denied by policy") -> ApprovalResponse:
    """Deny every request. Fails closed when used as a default handler."""

    return ApprovalResponse(request_id=request.request_id, approved=False, reason=reason)
