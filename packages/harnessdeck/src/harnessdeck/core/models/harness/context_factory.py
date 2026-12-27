"""Factory helper for generated harness contexts."""

from __future__ import annotations

from .harness_context import HarnessContext


def new_context(
    *,
    agent_name: str = "agent",
    agent_id: str | None = None,
    host_session_id: str | None = None,
    workspace: str | None = None,
) -> HarnessContext:
    """Create a context with generated identifiers (small test/CLI helper)."""

    import uuid

    return HarnessContext(
        agent_name=agent_name,
        agent_id=agent_id or f"{agent_name}-{uuid.uuid4().hex[:8]}",
        host_session_id=host_session_id or uuid.uuid4().hex,
        workspace=workspace,
    )
