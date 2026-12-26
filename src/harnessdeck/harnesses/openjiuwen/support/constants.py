"""Constants shared by the openJiuwen harness adapter."""

from __future__ import annotations

from pathlib import Path

ADAPTER_VERSION = "0.1.0"
TOOL_CALL_FRAME = "harnessdeck.tool_call"
TOOL_RESULT_FRAME = "harnessdeck.tool_result"
TOOL_ERROR_FRAME = "harnessdeck.tool_error"
INTERACTION_FRAME = "__interaction__"
IGNORED_RAW_FRAMES = frozenset({"context.usage", "tracer_agent", "tracer_workflow", "tracer_llm"})
DEFAULT_SYSTEM_PROMPT = "You are a helpful assistant."
DEFAULT_CHECKPOINT_DB = Path.home() / ".harnessdeck" / "openjiuwen" / "checkpoints.db"
CHECKPOINT_STORE_KIND = "openjiuwen.persistence.sqlite"
MAX_INTERACTION_ROUNDS = 8
STRUCTURED_OUTPUT_TOOL_NAME = "structured_output"
STRUCTURED_OUTPUT_DESCRIPTION = (
    "Submit the final result for this turn. Call this tool exactly once with JSON arguments "
    "that satisfy its input schema. Do not answer in plain text."
)
STRUCTURED_OUTPUT_REMINDER = (
    "[STRUCTURED OUTPUT] You must submit the final result by calling the "
    "`structured_output` tool exactly once with arguments that conform to its JSON schema. "
    "Do not answer in plain text; after the tool succeeds, stop."
)

__all__ = [
    "ADAPTER_VERSION",
    "CHECKPOINT_STORE_KIND",
    "DEFAULT_CHECKPOINT_DB",
    "DEFAULT_SYSTEM_PROMPT",
    "IGNORED_RAW_FRAMES",
    "INTERACTION_FRAME",
    "MAX_INTERACTION_ROUNDS",
    "STRUCTURED_OUTPUT_DESCRIPTION",
    "STRUCTURED_OUTPUT_REMINDER",
    "STRUCTURED_OUTPUT_TOOL_NAME",
    "TOOL_CALL_FRAME",
    "TOOL_ERROR_FRAME",
    "TOOL_RESULT_FRAME",
]
