"""Checkpoint validation and construction shared by every harness."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_info import HarnessInfo


def validate_checkpoint(context: HarnessContext, info: HarnessInfo) -> Checkpoint | None:
    """Validate resume policy and ownership, returning a checkpoint to reuse."""

    policy = context.resume_policy
    checkpoint = context.checkpoint
    if policy is ResumePolicy.NEW or checkpoint is None:
        if policy is ResumePolicy.REQUIRE:
            raise CheckpointError("resume_policy=REQUIRE needs a checkpoint")
        return None
    if checkpoint.harness != info.name:
        raise CheckpointError(
            f"checkpoint belongs to harness {checkpoint.harness!r}, not {info.name!r}"
        )
    if checkpoint.agent_id != context.agent_id:
        raise CheckpointError("checkpoint agent_id does not match the current context")
    if checkpoint.host_session_id != context.host_session_id:
        raise CheckpointError("checkpoint host_session_id does not match the current context")
    return checkpoint


def build_checkpoint(
    *,
    info: HarnessInfo,
    context: HarnessContext,
    native_session_id: str,
    sequence: int,
    data: Mapping[str, Any] | None = None,
) -> Checkpoint:
    """Create the next opaque checkpoint envelope for one harness cycle."""

    return Checkpoint(
        harness=info.name,
        harness_version=info.version,
        agent_id=context.agent_id,
        host_session_id=context.host_session_id,
        native_session_id=native_session_id,
        sequence=sequence,
        data=dict(data or {}),
    )


__all__ = ["build_checkpoint", "validate_checkpoint"]
