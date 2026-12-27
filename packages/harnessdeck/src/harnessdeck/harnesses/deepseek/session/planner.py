"""Plan DeepSeek session start or resume from a checkpoint."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from ....core.enums.lifecycle.resume_policy import ResumePolicy
from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.models.checkpoint import Checkpoint


@dataclass(frozen=True, slots=True)
class DeepSeekSessionPlan:
    """Resolved native session action for one harness cycle."""

    action: str
    session_id: str
    native_id: str


def plan_session(checkpoint: Checkpoint | None, policy: ResumePolicy) -> DeepSeekSessionPlan:
    """Choose start/resume and the native session id to use."""

    if checkpoint is None or policy is ResumePolicy.NEW:
        if policy is ResumePolicy.REQUIRE:
            raise CheckpointError(
                "resume_policy=REQUIRE needs a checkpoint with a native_session_id"
            )
        session_id = f"session-{uuid.uuid4().hex}"
        return DeepSeekSessionPlan(action="start", session_id=session_id, native_id=session_id)
    native = checkpoint.native_session_id
    if not native:
        if policy is ResumePolicy.REQUIRE:
            raise CheckpointError("checkpoint does not contain a native_session_id")
        session_id = f"session-{uuid.uuid4().hex}"
        return DeepSeekSessionPlan(action="start", session_id=session_id, native_id=session_id)
    return DeepSeekSessionPlan(action="resume", session_id=native, native_id=native)


__all__ = ["DeepSeekSessionPlan", "plan_session"]
