"""Scenario setup owned by the mock harness adapter for the generic examples."""

from __future__ import annotations

from typing import Any


def scenario(name: str, **options: Any) -> dict[str, Any]:
    """Return ``Runtime.open`` kwargs and prompts for one example scenario."""

    if name == "quickstart":
        return {"open_kwargs": {}, "prompts": ("hello HarnessDeck",)}
    if name == "tools":
        return {
            "open_kwargs": {"tools": [options["tool"]]},
            "prompts": ('tool:add {"a": 12, "b": 30}',),
        }
    if name == "approvals":
        return {
            "open_kwargs": {"tools": [options["tool"]], "approvals": options["approvals"]},
            "prompts": (
                'tool:deploy {"approval": true, "target": "staging"}',
                'tool:deploy {"approval": true, "target": "production"}',
            ),
        }
    if name == "user_input":
        return {
            "open_kwargs": {"tools": [options["tool"]], "user_inputs": options["user_inputs"]},
            "prompts": ("ask:What is your favorite color?",),
        }
    if name == "checkpoint":
        return {"open_kwargs": {}, "prompts": ("remember cobalt", "recall")}
    if name == "models":
        return {"open_kwargs": {}, "prompts": ("hello models",)}
    if name == "turn_control":
        return {
            "open_kwargs": {},
            "prompts": (
                "slow 0.01 40",
                "focus on tests",
                "slow 0.02 500",
                "slow 0.005 40",
            ),
        }
    if name == "mcp":
        raise ValueError("mock adapter does not support MCP tools")
    raise KeyError(f"unknown example scenario: {name!r}")


__all__ = ["scenario"]
