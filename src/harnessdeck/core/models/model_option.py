"""``ModelOption`` value object."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelOption:
    """A model a harness adapter can run, optionally with supported reasoning efforts."""

    id: str
    display_name: str | None = None
    efforts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("model id must not be empty")
        object.__setattr__(self, "efforts", tuple(self.efforts))
