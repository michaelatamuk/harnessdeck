"""Unit tests for ACP options, capabilities, planning, and identity."""

from __future__ import annotations

import base64
import sys
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    Checkpoint,
    CheckpointError,
    ConfigurationError,
    HarnessTurnError,
    McpServerSpec,
    ResumePolicy,
)
from harnessdeck.harnesses.acp.options import (
    build_client_capabilities,
    build_initialize_params,
    build_mcp_servers,
    build_prompt_blocks,
    build_session_setup_params,
    merge_mcp_specs,
    resolve_system_prompt,
    validate_additional_directories,
    validate_prompt_capabilities,
)
from harnessdeck.harnesses.acp.session import (
    checkpoint_data,
    plan_session,
    validate_checkpoint_identity,
)


def _checkpoint(native: str | None = "sess-1", **data: Any) -> Checkpoint:
    return Checkpoint(
        harness="acp",
        harness_version="0.1.0",
        agent_id="agent",
        host_session_id="session",
        native_session_id=native,
        sequence=1,
        data=data,
    )


def _mcp(name: str = "local", **overrides: Any) -> McpServerSpec:
    values: dict[str, Any] = {"name": name, "command": [sys.executable, "s.py"]}
    values.update(overrides)
    return McpServerSpec.from_mapping(values)


# ---------------------------------------------------------------------------
# MCP server mapping
# ---------------------------------------------------------------------------


def test_build_mcp_servers_maps_stdio_and_http() -> None:
    specs = [
        _mcp("local", env={"K": "V"}),
        McpServerSpec.from_mapping(
            {
                "name": "remote",
                "transport": "streamable-http",
                "url": "https://example.test/mcp",
                "headers": {"X-Test": "yes"},
            }
        ),
    ]
    entries = build_mcp_servers(
        specs, {"mcpCapabilities": {"http": True, "sse": False}}
    )
    assert entries == [
        {
            "name": "local",
            "command": str(Path(sys.executable)),
            "args": ["s.py"],
            "env": [{"name": "K", "value": "V"}],
        },
        {
            "type": "http",
            "name": "remote",
            "url": "https://example.test/mcp",
            "headers": [{"name": "X-Test", "value": "yes"}],
        },
    ]


def test_build_mcp_servers_requires_http_capability() -> None:
    spec = McpServerSpec.from_mapping(
        {"name": "remote", "transport": "streamable-http", "url": "https://x.test"}
    )
    with pytest.raises(ConfigurationError, match=r"mcpCapabilities\.http"):
        build_mcp_servers([spec], {"mcpCapabilities": {"http": False}})


def test_build_mcp_servers_rejects_cwd_and_missing_command(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cwd"):
        build_mcp_servers([_mcp("local", cwd=str(tmp_path))], {})
    missing = McpServerSpec.from_mapping(
        {"name": "missing", "command": ["definitely-missing-acp-mcp-command"]}
    )
    with pytest.raises(ConfigurationError, match="absolute path or on PATH"):
        build_mcp_servers([missing], {})
    absolute_missing = McpServerSpec.from_mapping(
        {"name": "missing", "command": [str(tmp_path / "missing-bin")]}
    )
    with pytest.raises(ConfigurationError, match="not found"):
        build_mcp_servers([absolute_missing], {})


def test_merge_mcp_specs_rejects_duplicates() -> None:
    assert [spec.name for spec in merge_mcp_specs([_mcp("a")], [_mcp("b")])] == ["a", "b"]
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        merge_mcp_specs([_mcp("Same")], [_mcp("same")])


# ---------------------------------------------------------------------------
# Prompt content
# ---------------------------------------------------------------------------


def test_build_prompt_blocks_supports_blocks_and_attachments(tmp_path: Path) -> None:
    image = tmp_path / "pixel.png"
    raw = b"\x89PNG\r\n\x1a\nfake"
    image.write_bytes(raw)
    blocks = build_prompt_blocks(
        {"text": "look", "images": [str(image)]},
        instructions="Be brief.",
    )
    assert blocks[0] == {"type": "text", "text": "Be brief."}
    assert blocks[1] == {"type": "text", "text": "look"}
    assert blocks[2] == {
        "type": "image",
        "data": base64.b64encode(raw).decode("ascii"),
        "mimeType": "image/png",
    }
    relative = build_prompt_blocks({"images": ["pixel.png"], "text": "x"}, cwd=str(tmp_path))
    assert relative[1]["mimeType"] == "image/png"
    encoded = build_prompt_blocks(
        [
            {"type": "audio", "data": "aGk=", "mimeType": "audio/wav"},
            {"type": "image", "data": "aGk=", "mimeType": "image/webp"},
            {
                "type": "resource",
                "resource": {"uri": "file:///a.txt", "text": "hello", "mimeType": "text/plain"},
            },
            {"type": "resource_link", "uri": "file:///b.pdf", "name": "b.pdf", "size": 5},
        ]
    )
    assert encoded[0] == {"type": "audio", "data": "aGk=", "mimeType": "audio/wav"}
    assert encoded[1] == {"type": "image", "data": "aGk=", "mimeType": "image/webp"}
    assert encoded[2]["resource"] == {
        "uri": "file:///a.txt",
        "text": "hello",
        "mimeType": "text/plain",
    }
    assert encoded[3] == {
        "type": "resource_link",
        "uri": "file:///b.pdf",
        "name": "b.pdf",
        "size": 5,
    }


@pytest.mark.parametrize(
    "content",
    [
        [],
        {"type": "video"},
        {"type": "text", "text": 5},
        {"type": "image", "data": "aGk=", "mimeType": "audio/wav"},
        {"type": "audio", "data": "aGk=", "mimeType": "image/png"},
        {"type": "resource", "resource": {"uri": "file:///a.txt"}},
        {"type": "resource_link", "uri": "file:///a.txt"},
    ],
)
def test_build_prompt_blocks_rejects_invalid_content(content: Any) -> None:
    with pytest.raises(HarnessTurnError) as exc_info:
        build_prompt_blocks(content)
    assert exc_info.value.code == "acp_invalid_input"


def test_validate_prompt_capabilities() -> None:
    validate_prompt_capabilities(
        [{"type": "text", "text": "x"}, {"type": "resource_link", "uri": "u", "name": "n"}],
        {},
    )
    full = {"promptCapabilities": {"image": True, "audio": True, "embeddedContext": True}}
    validate_prompt_capabilities(
        [
            {"type": "image", "data": "x", "mimeType": "image/png"},
            {"type": "audio", "data": "x", "mimeType": "audio/wav"},
            {"type": "resource", "resource": {"uri": "u", "text": "t"}},
        ],
        full,
    )
    for block, cap in (
        ({"type": "image", "data": "x", "mimeType": "image/png"}, "image"),
        ({"type": "audio", "data": "x", "mimeType": "audio/wav"}, "audio"),
        ({"type": "resource", "resource": {"uri": "u", "text": "t"}}, "embeddedContext"),
    ):
        with pytest.raises(HarnessTurnError) as exc_info:
            validate_prompt_capabilities([block], {})
        assert exc_info.value.code == "acp_unsupported_content"
        assert cap in exc_info.value.message


# ---------------------------------------------------------------------------
# Session setup parameters
# ---------------------------------------------------------------------------


def test_client_capabilities_and_initialize_params() -> None:
    assert build_client_capabilities(user_inputs=False) == {
        "fs": {"readTextFile": True, "writeTextFile": True}
    }
    assert build_client_capabilities(user_inputs=True) == {
        "fs": {"readTextFile": True, "writeTextFile": True},
        "elicitation": {"form": {}},
    }
    params = build_initialize_params(user_inputs=False)
    assert params["protocolVersion"] == 1
    assert params["clientInfo"] == {"name": "harnessdeck", "title": "HarnessDeck", "version": "0.1.0"}


def test_resolve_system_prompt_modes() -> None:
    assert resolve_system_prompt("", configured_mode=None, agent_capabilities={}) == (None, "")
    full = {"sessionCapabilities": {"systemPrompt": {"mode": {"override": {}}}}}
    assert resolve_system_prompt("Be brief.", configured_mode=None, agent_capabilities=full) == (
        {"mode": "append", "content": [{"type": "text", "text": "Be brief."}]},
        "",
    )
    assert resolve_system_prompt("Be brief.", configured_mode="override", agent_capabilities=full) == (
        {"mode": "override", "content": [{"type": "text", "text": "Be brief."}]},
        "",
    )
    append_only = {"sessionCapabilities": {"systemPrompt": {}}}
    with pytest.raises(ConfigurationError, match="override"):
        resolve_system_prompt("Be brief.", configured_mode="override", agent_capabilities=append_only)
    assert resolve_system_prompt("Be brief.", configured_mode=None, agent_capabilities={}) == (
        None,
        "Be brief.",
    )
    with pytest.raises(ConfigurationError, match="systemPrompt"):
        resolve_system_prompt("Be brief.", configured_mode="append", agent_capabilities={})


def test_build_session_setup_params_and_additional_directories() -> None:
    base = build_session_setup_params(cwd="/work", mcp_servers=[])
    assert base == {"cwd": "/work", "mcpServers": []}
    full = build_session_setup_params(
        cwd="/work",
        mcp_servers=[{"name": "local"}],
        additional_directories=["/extra"],
        system_prompt={"mode": "append", "content": []},
    )
    assert full == {
        "cwd": "/work",
        "mcpServers": [{"name": "local"}],
        "additionalDirectories": ["/extra"],
        "systemPrompt": {"mode": "append", "content": []},
    }
    assert validate_additional_directories((), agent_capabilities={}) == ()
    caps = {"sessionCapabilities": {"additionalDirectories": {}}}
    assert validate_additional_directories(("/extra",), agent_capabilities=caps) == ("/extra",)
    with pytest.raises(ConfigurationError, match="additionalDirectories"):
        validate_additional_directories(("/extra",), agent_capabilities={})


# ---------------------------------------------------------------------------
# Session planning and checkpoint identity
# ---------------------------------------------------------------------------


def test_plan_session_new_and_resume_selection() -> None:
    with pytest.raises(CheckpointError, match="REQUIRE"):
        plan_session(None, ResumePolicy.REQUIRE, {})
    assert plan_session(None, ResumePolicy.NEW, {}).action == "new"
    checkpoint = _checkpoint("sess-1")
    assert plan_session(checkpoint, ResumePolicy.NEW, {"sessionCapabilities": {"resume": {}}}).action == "new"
    resume_caps = {"loadSession": True, "sessionCapabilities": {"resume": {}}}
    plan = plan_session(checkpoint, ResumePolicy.REQUIRE, resume_caps)
    assert (plan.action, plan.session_id) == ("resume", "sess-1")
    load_caps = {"loadSession": True}
    plan = plan_session(checkpoint, ResumePolicy.IF_AVAILABLE, load_caps)
    assert (plan.action, plan.session_id) == ("load", "sess-1")
    with pytest.raises(CheckpointError, match="does not advertise"):
        plan_session(checkpoint, ResumePolicy.REQUIRE, {})
    assert plan_session(checkpoint, ResumePolicy.IF_AVAILABLE, {}).action == "new"
    with pytest.raises(CheckpointError, match="native_session_id"):
        plan_session(_checkpoint(None), ResumePolicy.REQUIRE, {})
    assert plan_session(_checkpoint(None), ResumePolicy.IF_AVAILABLE, {}).action == "new"


def test_checkpoint_identity_and_safe_data() -> None:
    data = checkpoint_data(
        cwd="/work",
        agent_info={"name": "agent", "title": "Agent", "version": "1.0.0", "extra": "ignored"},
    )
    assert data == {
        "protocol_version": 1,
        "cwd": "/work",
        "agent_name": "agent",
        "agent_title": "Agent",
        "agent_version": "1.0.0",
    }
    checkpoint = _checkpoint("sess-1", **data)
    validate_checkpoint_identity(checkpoint, cwd="/work", agent_info={"name": "agent"})
    validate_checkpoint_identity(_checkpoint("sess-1"), cwd="/any", agent_info={"name": "any"})
    with pytest.raises(ConfigurationError, match="different cwd"):
        validate_checkpoint_identity(checkpoint, cwd="/other", agent_info={"name": "agent"})
    with pytest.raises(ConfigurationError, match="different agent"):
        validate_checkpoint_identity(checkpoint, cwd="/work", agent_info={"name": "other"})
    bad_protocol = _checkpoint("sess-1", protocol_version=2)
    with pytest.raises(ConfigurationError, match="protocol_version"):
        validate_checkpoint_identity(bad_protocol, cwd="/work")
