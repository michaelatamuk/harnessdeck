"""``UserInputResponse`` declaration."""

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class UserInputResponse:
    """The host's answer to a ``UserInputRequest``.

    ``text`` suits single free-form prompts. ``answers`` maps question text to
    an answer for structured multi-question requests.
    """

    request_id: str
    text: str | None = None
    answers: Mapping[str, str] = field(default_factory=dict)
