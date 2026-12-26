"""Unit tests for the portable McpServerSpec contract."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck import ConfigurationError, McpServerSpec, McpTransport


def test_from_mapping_normalizes_stdio_server() -> None:
    spec = McpServerSpec.from_mapping(
        {
            "name": " fixture ",
            "command": "python",
            "args": ["-m", "server"],
            "env": {"TOKEN": "secret"},
            "cwd": ".",
            "timeout_s": 10,
        }
    )
    assert spec.name == "fixture"
    assert spec.transport is McpTransport.STDIO
    assert spec.command == ("python", "-m", "server")
    assert dict(spec.env) == {"TOKEN": "secret"}
    assert spec.timeout_s == 10.0
    assert "secret" not in repr(spec)


def test_from_mapping_accepts_http_alias_and_hides_headers() -> None:
    spec = McpServerSpec.from_mapping(
        {
            "name": "remote",
            "transport": "http",
            "url": " https://example.invalid/mcp ",
            "headers": {"Authorization": "Bearer hidden"},
        }
    )
    assert spec.transport is McpTransport.STREAMABLE_HTTP
    assert spec.url == "https://example.invalid/mcp"
    assert dict(spec.headers) == {"Authorization": "Bearer hidden"}
    assert "hidden" not in repr(spec)


def test_from_value_accepts_spec_or_mapping_and_rejects_other_types() -> None:
    spec = McpServerSpec(name="local", command=("python", "server.py"))
    assert McpServerSpec.from_value(spec) is spec
    parsed = McpServerSpec.from_value({"name": "local", "command": "python"})
    assert parsed.name == "local"
    with pytest.raises(ConfigurationError, match="mapping or McpServerSpec"):
        McpServerSpec.from_value(object())


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"name": "x"}, "requires a non-empty command"),
        ({"name": "x", "transport": "sse"}, "transport must be"),
        ({"name": "x", "transport": "http"}, "requires a non-empty url"),
        ({"name": "x", "command": "run", "url": "https://x"}, "does not accept url"),
        ({"name": "x", "transport": "http", "url": "https://x", "command": "run"}, "does not accept command"),
        ({"transport": "stdio", "command": "run"}, "name must be"),
        ({"name": "x", "command": "run", "extra": 1}, "unknown MCP server config keys"),
        ({"name": "x", "command": "run", "env": {"A": 1}}, "env must map strings"),
        ({"name": "x", "command": "run", "timeout_s": 0}, "timeout_s"),
        ({"name": "x", "command": "run", "args": "not-a-sequence"}, "args must be"),
    ],
)
def test_invalid_mcp_server_mappings_are_rejected(entry: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        McpServerSpec.from_mapping(entry)
