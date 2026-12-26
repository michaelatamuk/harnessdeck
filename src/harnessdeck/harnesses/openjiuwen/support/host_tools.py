"""Bridge portable HarnessDeck host tools into native openJiuwen tools."""

from __future__ import annotations

from typing import Any

from ....core.models.tools.host_tool import HostTool


def to_native_tool(sdk: dict[str, Any], tool: HostTool) -> Any:
    """Wrap one portable host tool as an openJiuwen LocalFunction."""

    LocalFunction = sdk["LocalFunction"]
    ToolCard = sdk["ToolCard"]
    card = ToolCard(
        name=tool.name,
        description=tool.description,
        input_params=dict(tool.input_schema),
    )

    async def _invoke(**arguments: Any) -> Any:
        return await tool.invoke(arguments)

    return LocalFunction(card=card, func=_invoke)


__all__ = ["to_native_tool"]
