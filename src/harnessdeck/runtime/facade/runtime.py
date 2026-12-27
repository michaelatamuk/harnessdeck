"""High-level runtime facade over harness adapters."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.interactions.approvals.approval_handler import ApprovalHandler
from ...core.interactions.user_inputs.user_input_handler import UserInputHandler
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_info import HarnessInfo
from ...core.models.mcp.mcp_server_spec import McpServerSpec
from ...core.models.skills import Skill
from ...core.models.tools.host_tool import HostTool
from ...core.protocols.harness import Harness
from ..registry import HarnessRegistry, default_registry
from .runtime_session import RuntimeSession
from .skill_instructions import compose_instructions, normalize_skills


class Runtime:
    """One user-facing entry point for every registered harness adapter."""

    def __init__(self, registry: HarnessRegistry | None = None) -> None:
        self.registry = registry if registry is not None else default_registry()

    def harnesses(self) -> tuple[str, ...]:
        """Return the names of available harnesses."""

        return self.registry.names()

    def info(self, harness: str) -> HarnessInfo:
        return self.registry.get(harness).info

    def infos(self) -> dict[str, HarnessInfo]:
        return self.registry.infos()

    async def open(
        self,
        harness: str = "mock",
        *,
        agent_name: str | None = None,
        agent_id: str | None = None,
        host_session_id: str | None = None,
        workspace: str | Path | None = None,
        instructions: str = "",
        env: Mapping[str, str] | None = None,
        metadata: Mapping[str, Any] | None = None,
        approvals: ApprovalHandler | None = None,
        user_inputs: UserInputHandler | None = None,
        tools: Sequence[HostTool] | None = None,
        mcp_servers: Sequence[McpServerSpec | Mapping[str, Any]] | None = None,
        skills: Sequence[Skill | str | Path] | None = None,
        checkpoint: Checkpoint | None = None,
        resume_policy: ResumePolicy | str = ResumePolicy.NEW,
        config: Mapping[str, Any] | None = None,
    ) -> RuntimeSession:
        """Create, configure, and start a harness.

        ``config`` is the only harness-specific escape hatch and is passed to
        the adapter after validation. Everything else is part of the common
        contract. Portable ``skills`` are composed into the session
        ``instructions`` so every adapter receives the same skill text.
        """

        adapter = self.registry.get(harness)
        harness_instance = adapter.create(config or {})
        if not isinstance(harness_instance, Harness):
            raise ConfigurationError(
                f"harness adapter {harness!r} create() did not return a Harness-compatible object"
            )
        resume_policy = ResumePolicy(resume_policy)

        if checkpoint is not None and resume_policy is not ResumePolicy.NEW:
            agent_id = agent_id or checkpoint.agent_id
            host_session_id = host_session_id or checkpoint.host_session_id
        agent_name = agent_name or "agent"
        agent_id = agent_id or f"{agent_name}-{uuid.uuid4().hex[:8]}"
        host_session_id = host_session_id or uuid.uuid4().hex
        workspace_str = str(Path(workspace).expanduser().resolve()) if workspace is not None else None

        tool_tuple = tuple(tools or ())
        for tool in tool_tuple:
            if not isinstance(tool, HostTool):
                raise ConfigurationError("tools must contain HostTool instances")
        mcp_tuple = tuple(McpServerSpec.from_value(entry) for entry in (mcp_servers or ()))
        seen_mcp_names: set[str] = set()
        for server in mcp_tuple:
            normalized = server.name.strip().lower()
            if normalized in seen_mcp_names:
                raise ConfigurationError(f"duplicate MCP server name: {server.name!r}")
            seen_mcp_names.add(normalized)
        skill_tuple = normalize_skills(skills)
        composed_instructions = compose_instructions(instructions, skill_tuple)

        context = HarnessContext(
            agent_name=agent_name,
            agent_id=agent_id,
            host_session_id=host_session_id,
            workspace=workspace_str,
            instructions=composed_instructions,
            env=dict(env or {}),
            metadata=dict(metadata or {}),
            checkpoint=checkpoint,
            resume_policy=resume_policy,
            approvals=approvals,
            user_inputs=user_inputs,
            tools=tool_tuple,
            mcp_servers=mcp_tuple,
        )
        await harness_instance.start(context)
        return RuntimeSession(harness_instance, context)


__all__ = ["Runtime"]
