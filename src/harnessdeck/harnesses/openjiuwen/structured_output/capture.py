"""Schema validation and capture for one openJiuwen structured-output tool."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError


class OpenJiuwenStructuredOutputCapture:
    """Validate and capture a tool-submitted JSON object against a fixed schema."""

    tool_name = "structured_output"

    def __init__(self, schema: Mapping[str, Any]) -> None:
        self.schema: dict[str, Any] = dict(schema)
        self.captured: dict[str, Any] | None = None
        self._jsonschema: Any = None
        self._validator: Any = None
        self._prepare_validator()

    def _prepare_validator(self) -> None:
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - optional dependency guard
            raise ConfigurationError(
                "openjiuwen structured output requires jsonschema; install "
                "`pip install 'harnessdeck[openjiuwen]'`"
            ) from None
        try:
            validator_class = jsonschema.validators.validator_for(self.schema)
            validator_class.check_schema(self.schema)
            self._validator = validator_class(self.schema)
        except Exception as exc:
            raise ConfigurationError(f"invalid openjiuwen output_schema: {exc}") from None
        self._jsonschema = jsonschema

    def reset(self) -> None:
        """Clear the captured value before a new HarnessDeck turn."""

        self.captured = None

    def submit(self, arguments: Mapping[str, Any]) -> dict[str, bool]:
        """Validate one model submission and capture it when valid."""

        candidate = dict(arguments)
        try:
            self._validator.validate(candidate)
        except self._jsonschema.ValidationError as exc:
            location = ".".join(str(part) for part in exc.absolute_path)
            detail = f"{location}: {exc.message}" if location else str(exc.message)
            raise ValueError(f"structured output does not match output_schema: {detail}") from None
        self.captured = candidate
        return {"accepted": True}


__all__ = ["OpenJiuwenStructuredOutputCapture"]
