"""Build the openJiuwen tool that accepts schema-constrained final output."""

from __future__ import annotations

from typing import Any

from ..support.constants import STRUCTURED_OUTPUT_DESCRIPTION, STRUCTURED_OUTPUT_TOOL_NAME
from .capture import OpenJiuwenStructuredOutputCapture


def make_structured_output_tool(
    sdk: dict[str, Any], capture: OpenJiuwenStructuredOutputCapture
) -> Any:
    """Create a native openJiuwen tool whose input schema is ``output_schema``."""

    LocalFunction = sdk["LocalFunction"]
    ToolCard = sdk["ToolCard"]
    card = ToolCard(
        name=STRUCTURED_OUTPUT_TOOL_NAME,
        description=STRUCTURED_OUTPUT_DESCRIPTION,
        input_params=dict(capture.schema),
    )

    async def _submit(**arguments: Any) -> dict[str, bool]:
        return capture.submit(arguments)

    return LocalFunction(card=card, func=_submit)


__all__ = ["make_structured_output_tool"]
