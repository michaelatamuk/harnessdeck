"""Plan Codex thread start, resume, or fork from a checkpoint."""

from __future__ import annotations

from dataclasses import dataclass

from ....core.enums.lifecycle.resume_policy import ResumePolicy
from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.checkpoint import Checkpoint
from ..config import CodexConfig


@dataclass(frozen=True, slots=True)
class CodexSessionPlan:
    """Resolved thread action for opening one Codex harness cycle."""

    action: str
    source_thread_id: str | None = None


def plan_session(
    config: CodexConfig,
    checkpoint: Checkpoint | None,
    policy: ResumePolicy,
) -> CodexSessionPlan:
    """Choose start/resume/fork from config, checkpoint, and resume policy."""

    if checkpoint is None or policy is ResumePolicy.NEW:
        if config.fork_session:
            raise ConfigurationError(
                "fork_session requires a codex checkpoint session to resume"
            )
        return CodexSessionPlan(action="start")
    native = checkpoint.native_session_id
    if not native:
        if policy is ResumePolicy.REQUIRE:
            raise CheckpointError("checkpoint does not contain a native_session_id")
        if config.fork_session:
            raise ConfigurationError(
                "fork_session requires a codex checkpoint session to resume"
            )
        return CodexSessionPlan(action="start")
    action = "fork" if config.fork_session else "resume"
    return CodexSessionPlan(action=action, source_thread_id=native)


__all__ = ["CodexSessionPlan", "plan_session"]
