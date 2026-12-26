"""``HarnessInfo`` value object."""

from dataclasses import dataclass, field

from ...enums.operations.capability import Capability
from ...enums.operations.host_capability import HostCapability
from ..constants import PROTOCOL_VERSION


@dataclass(frozen=True, slots=True)
class HarnessInfo:
    """Static identity and capability declaration of a harness adapter."""

    name: str
    version: str
    description: str = ""
    protocol_version: str = PROTOCOL_VERSION
    capabilities: frozenset[Capability] = field(default_factory=frozenset)
    required_host_capabilities: frozenset[HostCapability] = field(default_factory=frozenset)
    optional_host_capabilities: frozenset[HostCapability] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("harness name must not be empty")
        if not self.version.strip():
            raise ValueError("harness version must not be empty")
        object.__setattr__(self, "capabilities", frozenset(self.capabilities))
        object.__setattr__(
            self, "required_host_capabilities", frozenset(self.required_host_capabilities)
        )
        object.__setattr__(
            self, "optional_host_capabilities", frozenset(self.optional_host_capabilities)
        )
        overlap = self.required_host_capabilities & self.optional_host_capabilities
        if overlap:
            names = ", ".join(sorted(item.value for item in overlap))
            raise ValueError(f"host capabilities cannot be both required and optional: {names}")

    def supports(self, capability: Capability) -> bool:
        """Return whether the adapter advertises ``capability``."""

        return capability in self.capabilities
