"""Validate Claude checkpoint resume ids against saved sessions."""

from __future__ import annotations

from typing import Any

from ....core.enums.lifecycle.resume_policy import ResumePolicy
from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.checkpoint import Checkpoint
from ..config import ClaudeConfig


async def session_available(
    sdk: dict[str, Any],
    session_id: str,
    cwd: str,
    session_store: Any | None = None,
) -> bool:
    """Return whether the SDK/store can find a saved session."""

    try:
        if session_store is not None:
            getter = sdk.get("get_session_info_from_store")
            if not callable(getter):
                return True
            return await getter(session_store, session_id, directory=cwd) is not None
        getter = sdk.get("get_session_info")
        if not callable(getter):
            return True
        return getter(session_id, directory=cwd) is not None
    except ValueError:
        return False
    except Exception:
        return True


async def resolve_resume(
    *,
    sdk: dict[str, Any],
    config: ClaudeConfig,
    checkpoint: Checkpoint | None,
    resume_policy: ResumePolicy,
    cwd: str,
) -> str | None:
    """Resolve the Claude session id to resume under the given policy."""

    if checkpoint is None or resume_policy is ResumePolicy.NEW:
        return None
    native = checkpoint.native_session_id
    if not native:
        if resume_policy is ResumePolicy.REQUIRE:
            raise CheckpointError("checkpoint does not contain a native_session_id")
        return None
    if config.continue_conversation:
        raise ConfigurationError(
            "continue_conversation cannot be combined with checkpoint resume"
        )
    available = await session_available(sdk, native, cwd, config.session_store)
    if not available:
        if resume_policy is ResumePolicy.REQUIRE:
            raise CheckpointError("claude session is not available for resume")
        return None
    return native


__all__ = ["resolve_resume", "session_available"]
