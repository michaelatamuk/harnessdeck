"""DeepSeek SDK configuration, patch, and input builders."""

from .mcp_patch import (
    McpPatchWorkspace,
    build_mcp_patch_text,
    merge_mcp_specs,
    resolve_patches,
)
from .runtime_config import (
    effective_route,
    merged_env,
    resolve_dsh_home,
    runtime_kwargs,
)
from .turn_input import build_prompt_blocks

__all__ = [
    "McpPatchWorkspace",
    "build_mcp_patch_text",
    "build_prompt_blocks",
    "effective_route",
    "merge_mcp_specs",
    "merged_env",
    "resolve_dsh_home",
    "resolve_patches",
    "runtime_kwargs",
]
