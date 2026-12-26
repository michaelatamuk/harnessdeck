"""DeepSeek interaction bridges for approvals and native user questions."""

from .approvals import APPROVAL_REQUEST, DeepSeekApprovalBridge
from .user_questions import build_user_question_answer, make_user_question_handler

__all__ = [
    "APPROVAL_REQUEST",
    "DeepSeekApprovalBridge",
    "build_user_question_answer",
    "make_user_question_handler",
]
