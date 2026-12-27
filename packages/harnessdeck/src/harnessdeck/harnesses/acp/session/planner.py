"""Plan ACP session setup from a checkpoint and agent capabilities."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ....core.enums.lifecycle.resume_policy import ResumePolicy
from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.models.checkpoint import Checkpoint


@dataclass(frozen=True, slots=True)
class AcpSessionPlan:
    """Resolved ACP session setup action for one harness cycle."""

    action: str
    session_id: str | None = None


def agent_supports_resume(agent_capabilities: Mapping[str, Any]) -> bool:
    session_caps = agent_capabilities.get("sessionCapabilities")
    if not isinstance(session_caps, Mapping):
        return False
    return isinstance(session_caps.get("resume"), Mapping)


def agent_supports_load(agent_capabilities: Mapping[str, Any]) -> bool:
    return agent_capabilities.get("loadSession") is True


def plan_session(
    checkpoint: Checkpoint | None,
    policy: ResumePolicy,
    agent_capabilities: Mapping[str, Any],
) -> AcpSessionPlan:
    """Choose session/new, session/resume, or session/load."""

    if checkpoint is None or policy is ResumePolicy.NEW:
        if policy is ResumePolicy.REQUIRE:
            raise CheckpointError("resume_policy=REQUIRE needs a checkpoint with a native_session_id")
        return AcpSessionPlan(action="new")
    native = checkpoint.native_session_id
    if not native:
        if policy is ResumePolicy.REQUIRE:
            raise CheckpointError("checkpoint does not contain a native_session_id")
        return AcpSessionPlan(action="new")
    if agent_supports_resume(agent_capabilities):
        return AcpSessionPlan(action="resume", session_id=native)
    if agent_supports_load(agent_capabilities):
        return AcpSessionPlan(action="load", session_id=native)
    if policy is ResumePolicy.REQUIRE:
        raise CheckpointError(
            "ACP agent does not advertise sessionCapabilities.resume or loadSession"
        )
    return AcpSessionPlan(action="new")


__all__ = [
    "AcpSessionPlan",
    "agent_supports_load",
    "agent_supports_resume",
    "plan_session",
]
