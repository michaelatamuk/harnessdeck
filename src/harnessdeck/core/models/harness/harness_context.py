"""``HarnessContext`` value object."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ...enums.lifecycle.resume_policy import ResumePolicy
from ...enums.operations.host_capability import HostCapability
from ...interactions.approvals.approval_handler import ApprovalHandler
from ...interactions.user_inputs.user_input_handler import UserInputHandler
from ..checkpoint import Checkpoint
from ..mcp.mcp_server_spec import McpServerSpec
from ..tools.host_tool import HostTool


@dataclass(frozen=True, slots=True)
class HarnessContext:
    """Host-supplied environment for one harness lifecycle."""

    agent_name: str = "agent"
    agent_id: str = "agent"
    host_session_id: str = "session"
    workspace: str | None = None
    instructions: str = ""
    env: Mapping[str, str] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    checkpoint: Checkpoint | None = None
    resume_policy: ResumePolicy = ResumePolicy.NEW
    approvals: ApprovalHandler | None = None
    user_inputs: UserInputHandler | None = None
    tools: tuple[HostTool, ...] = ()
    mcp_servers: tuple[McpServerSpec, ...] = ()

    def __post_init__(self) -> None:
        if not self.agent_id.strip():
            raise ValueError("agent_id must not be empty")
        if not self.host_session_id.strip():
            raise ValueError("host_session_id must not be empty")
        for key, value in self.env.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise TypeError("env must map strings to strings")
        tools = tuple(self.tools)
        mcp_servers = tuple(self.mcp_servers)
        for tool in tools:
            if not isinstance(tool, HostTool):
                raise TypeError("tools must contain HostTool instances")
        for server in mcp_servers:
            if not isinstance(server, McpServerSpec):
                raise TypeError("mcp_servers must contain McpServerSpec instances")
        object.__setattr__(self, "tools", tools)
        object.__setattr__(self, "mcp_servers", mcp_servers)

    @property
    def host_capabilities(self) -> frozenset[HostCapability]:
        """Host services available for this cycle, derived from supplied handlers."""

        capabilities: set[HostCapability] = set()
        if self.approvals is not None:
            capabilities.add(HostCapability.TOOL_APPROVAL)
        if self.user_inputs is not None:
            capabilities.add(HostCapability.USER_INPUT)
        return frozenset(capabilities)
