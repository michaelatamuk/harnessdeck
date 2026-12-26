"""``McpTransport`` enumeration."""

from enum import StrEnum


class McpTransport(StrEnum):
    """Transport carried by a portable MCP server specification."""

    STDIO = "stdio"
    STREAMABLE_HTTP = "streamable-http"
