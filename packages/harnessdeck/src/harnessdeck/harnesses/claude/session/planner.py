"""Plan Claude session ids, resume, and fork options."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from ....core.errors.system.configuration_error import ConfigurationError
from ..config import ClaudeConfig


@dataclass(frozen=True, slots=True)
class ClaudeSessionPlan:
    """Resolved session options for one Claude client connection."""

    session_id: str | None
    resume: str | None
    fork: bool
    native_id: str | None


def plan_session(config: ClaudeConfig, resume_id: str | None) -> ClaudeSessionPlan:
    """Choose session_id/resume/fork from config and a validated resume id."""

    if config.continue_conversation and resume_id is None:
        return ClaudeSessionPlan(session_id=None, resume=None, fork=False, native_id=None)
    if resume_id is not None:
        if config.fork_session:
            new_id = str(uuid.uuid4())
            return ClaudeSessionPlan(
                session_id=new_id, resume=resume_id, fork=True, native_id=new_id
            )
        return ClaudeSessionPlan(session_id=None, resume=resume_id, fork=False, native_id=resume_id)
    if config.fork_session:
        raise ConfigurationError("fork_session requires a checkpoint session to resume")
    new_id = config.session_id or str(uuid.uuid4())
    return ClaudeSessionPlan(session_id=new_id, resume=None, fork=False, native_id=new_id)


__all__ = ["ClaudeSessionPlan", "plan_session"]
