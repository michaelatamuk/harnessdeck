"""Constants shared by the openJiuwen harness adapter."""

from __future__ import annotations

from pathlib import Path

ADAPTER_VERSION = "0.1.0"
TOOL_CALL_FRAME = "harnessdeck.tool_call"
TOOL_RESULT_FRAME = "harnessdeck.tool_result"
TOOL_ERROR_FRAME = "harnessdeck.tool_error"
IGNORED_RAW_FRAMES = frozenset({"context.usage", "tracer_agent", "tracer_workflow", "tracer_llm"})
DEFAULT_SYSTEM_PROMPT = "You are a helpful assistant."
DEFAULT_CHECKPOINT_DB = Path.home() / ".harnessdeck" / "openjiuwen" / "checkpoints.db"

__all__ = [
    "ADAPTER_VERSION",
    "DEFAULT_CHECKPOINT_DB",
    "DEFAULT_SYSTEM_PROMPT",
    "IGNORED_RAW_FRAMES",
    "TOOL_CALL_FRAME",
    "TOOL_ERROR_FRAME",
    "TOOL_RESULT_FRAME",
]
