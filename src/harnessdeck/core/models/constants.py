"""Protocol version and JSON value typing."""

from typing import TypeAlias

PROTOCOL_VERSION = "0.1"

JsonValue: TypeAlias = (
    str | int | float | bool | list["JsonValue"] | dict[str, "JsonValue"] | None
)
