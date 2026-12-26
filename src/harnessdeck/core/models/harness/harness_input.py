"""``HarnessInput`` value object."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..constants import JsonValue


@dataclass(frozen=True, slots=True)
class HarnessInput:
    """One user or host input accepted by a harness."""

    content: JsonValue
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def text(self) -> str:
        """Return text content, or a compact JSON rendering for non-text content."""

        if isinstance(self.content, str):
            return self.content
        import json

        return json.dumps(self.content, ensure_ascii=False, separators=(",", ":"))
