"""Lazy loader for the optional openJiuwen SDK."""

from __future__ import annotations

from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError

_SDK: dict[str, Any] | None = None


def load_openjiuwen_sdk() -> dict[str, Any]:
    """Import openJiuwen lazily and cache the public names the adapter uses."""

    global _SDK
    if _SDK is not None:
        return _SDK
    try:
        from openjiuwen.core.foundation.tool import McpServerConfig
        from openjiuwen.core.runner import Runner
        from openjiuwen.core.session.agent import create_agent_session
        from openjiuwen.core.session.checkpointer.checkpointer import (
            CheckpointerConfig,
            CheckpointerFactory,
        )
        from openjiuwen.core.single_agent import AgentCard, ReActAgent, ReActAgentConfig
        from openjiuwen.core.single_agent.rail.base import AgentRail, ToolCallInputs
    except ImportError:  # pragma: no cover - depends on optional package
        raise HarnessTurnError(
            "openjiuwen is required for the openjiuwen harness adapter; install it with "
            "`pip install 'harnessdeck[openjiuwen]'`",
            code="dependency_missing",
            category="configuration",
        ) from None
    try:
        from openjiuwen.core.session.stream.base import OutputSchema
    except ImportError:  # pragma: no cover - version-specific import path
        from openjiuwen.core.session.stream import OutputSchema

    _SDK = {
        "Runner": Runner,
        "AgentCard": AgentCard,
        "ReActAgent": ReActAgent,
        "ReActAgentConfig": ReActAgentConfig,
        "AgentRail": AgentRail,
        "ToolCallInputs": ToolCallInputs,
        "OutputSchema": OutputSchema,
        "McpServerConfig": McpServerConfig,
        "create_agent_session": create_agent_session,
        "CheckpointerConfig": CheckpointerConfig,
        "CheckpointerFactory": CheckpointerFactory,
    }
    return _SDK
