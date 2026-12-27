"""``ModelSelection`` value object."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelSelection:
    """Model and/or reasoning effort to apply to subsequent turns."""

    model: str | None = None
    effort: str | None = None

    def __post_init__(self) -> None:
        if self.model is None and self.effort is None:
            raise ValueError("model selection must set a model, an effort, or both")
        for name in ("model", "effort"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} must be a non-empty string when provided")
