"""``UserInputHandler`` declaration."""

from collections.abc import Awaitable
from typing import Protocol, runtime_checkable

from .user_input_request import UserInputRequest
from .user_input_response import UserInputResponse


@runtime_checkable
class UserInputHandler(Protocol):
    """Async callback that supplies user input requested by a harness."""

    def __call__(self, request: UserInputRequest) -> Awaitable[UserInputResponse]: ...
