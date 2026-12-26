"""Unit tests for DeepSeek options, patches, routing, and session planning."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    Checkpoint,
    CheckpointError,
    ConfigurationError,
    HarnessContext,
    HarnessTurnError,
    McpServerSpec,
    ResumePolicy,
)
from harnessdeck.harnesses.deepseek import DeepSeekConfig
from harnessdeck.harnesses.deepseek.options import (
    McpPatchWorkspace,
    build_mcp_patch_text,
    build_prompt_blocks,
    effective_route,
    merge_mcp_specs,
    merged_env,
    resolve_dsh_home,
    resolve_patches,
    runtime_kwargs,
)
from harnessdeck.harnesses.deepseek.options.mcp_patch import mcp_server_entry
from harnessdeck.harnesses.deepseek.session import (
    checkpoint_data,
    checkpoint_values,
    plan_session,
    validate_checkpoint_identity,
)


def _context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {"agent_name": "agent", "workspace": "."}
    values.update(overrides)
    return HarnessContext(**values)


def _checkpoint(native: str | None = "session-native", **data: Any) -> Checkpoint:
    return Checkpoint(
        harness="deepseek",
        harness_version="0.1.0",
        agent_id="agent",
        host_session_id="session",
        native_session_id=native,
        sequence=1,
        data=data,
    )


def _mcp(name: str = "local", **overrides: Any) -> McpServerSpec:
    values: dict[str, Any] = {"name": name, "transport": "stdio", "command": ["python", "s.py"]}
    values.update(overrides)
    return McpServerSpec.from_mapping(values)


# ---------------------------------------------------------------------------
# Prompt input
# ---------------------------------------------------------------------------


def test_build_prompt_blocks_prepends_instructions() -> None:
    assert build_prompt_blocks("hello", instructions="Be brief.") == [
        {"type": "text", "text": "Be brief."},
        {"type": "text", "text": "hello"},
    ]
    assert build_prompt_blocks("just text") == [{"type": "text", "text": "just text"}]


def test_build_prompt_blocks_accepts_text_mapping_and_local_image(tmp_path: Path) -> None:
    image = tmp_path / "pixel.png"
    raw = b"\x89PNG\r\n\x1a\nfake-image"
    image.write_bytes(raw)
    blocks = build_prompt_blocks({"text": "look", "images": [str(image)]})
    assert blocks == [
        {"type": "text", "text": "look"},
        {
            "type": "image",
            "data": base64.b64encode(raw).decode("ascii"),
            "mimeType": "image/png",
        },
    ]


def test_build_prompt_blocks_accepts_encoded_image_and_local_image_blocks(
    tmp_path: Path,
) -> None:
    image = tmp_path / "picture.jpg"
    image.write_bytes(b"jpg-bytes")
    blocks = build_prompt_blocks(
        [
            {"type": "image", "data": "aGk=", "mimeType": "image/webp"},
            {"type": "local_image", "path": str(image)},
            {"type": "text", "text": "caption"},
        ],
        cwd=str(tmp_path),
    )
    assert blocks[0] == {"type": "image", "data": "aGk=", "mimeType": "image/webp"}
    assert blocks[1]["type"] == "image"
    assert blocks[1]["mimeType"] == "image/jpeg"
    assert blocks[2] == {"type": "text", "text": "caption"}


def test_build_prompt_blocks_relative_image_resolves_against_cwd(tmp_path: Path) -> None:
    image = tmp_path / "pixel.png"
    image.write_bytes(b"png")
    blocks = build_prompt_blocks({"text": "look", "images": ["pixel.png"]}, cwd=str(tmp_path))
    assert blocks[1]["mimeType"] == "image/png"


@pytest.mark.parametrize(
    "content",
    [
        [],
        {"type": "audio"},
        {"type": "text", "text": 5},
        {"type": "image", "data": "aGk=", "mimeType": "image/bmp"},
    ],
)
def test_build_prompt_blocks_rejects_invalid_content(content: Any) -> None:
    with pytest.raises(HarnessTurnError) as exc_info:
        build_prompt_blocks(content)
    assert exc_info.value.code == "deepseek_invalid_input"


def test_build_prompt_blocks_rejects_bad_or_missing_local_image(tmp_path: Path) -> None:
    unsupported = tmp_path / "image.bmp"
    unsupported.write_bytes(b"bmp")
    with pytest.raises(HarnessTurnError):
        build_prompt_blocks({"images": [str(unsupported)], "text": "x"})
    with pytest.raises(HarnessTurnError):
        build_prompt_blocks({"images": [str(tmp_path / "missing.png")], "text": "x"})


# ---------------------------------------------------------------------------
# MCP patch generation
# ---------------------------------------------------------------------------


def test_mcp_server_entry_maps_portable_spec_fields() -> None:
    stdio = _mcp(
        "local",
        env={"K": "V"},
        cwd="/work",
        timeout_s=1.5,
    )
    assert mcp_server_entry(stdio) == {
        "transport": "stdio",
        "command": "python",
        "args": ["s.py"],
        "env": {"K": "V"},
        "cwd": "/work",
        "startupTimeoutMs": 1500,
        "toolCallTimeoutMs": 1500,
    }
    remote = McpServerSpec.from_mapping(
        {
            "name": "remote",
            "transport": "streamable-http",
            "url": "https://example.test/mcp",
            "headers": {"X-Test": "yes"},
        }
    )
    assert mcp_server_entry(remote) == {
        "transport": "streamable-http",
        "url": "https://example.test/mcp",
        "headers": {"X-Test": "yes"},
    }


@pytest.mark.parametrize("name", ["bad name", "x" * 33, "name.with.dot"])
def test_mcp_server_entry_rejects_invalid_names(name: str) -> None:
    with pytest.raises(ConfigurationError, match="MCP server name"):
        mcp_server_entry(_mcp(name))


def test_build_mcp_patch_text_targets_mcp_manager_row() -> None:
    remote = McpServerSpec.from_mapping(
        {"name": "remote", "transport": "streamable-http", "url": "https://x.test"}
    )
    text = build_mcp_patch_text([_mcp("local"), remote])
    patch = json.loads(text)
    assert patch == [
        {
            "id": "mcp-manager",
            "config": {
                "servers": {
                    "local": {
                        "transport": "stdio",
                        "command": "python",
                        "args": ["s.py"],
                    },
                    "remote": {"transport": "streamable-http", "url": "https://x.test"},
                }
            },
        }
    ]


def test_merge_mcp_specs_rejects_case_insensitive_duplicates() -> None:
    assert [spec.name for spec in merge_mcp_specs([_mcp("a")], [_mcp("b")])] == ["a", "b"]
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        merge_mcp_specs([_mcp("Same")], [_mcp("same")])


def test_resolve_patches_writes_temporary_patch_and_cleans_up(tmp_path: Path) -> None:
    user_patch = tmp_path / "user.yml"
    workspace = McpPatchWorkspace()
    try:
        patches = resolve_patches(
            workspace,
            profile="sdk",
            user_patches=[str(user_patch)],
            specs=[_mcp("local")],
        )
        assert patches[0] == str(user_patch.resolve())
        assert workspace.path is not None
        assert patches[1] == str(workspace.path)
        patch = json.loads(workspace.path.read_text(encoding="utf-8"))
        assert patch[0]["id"] == "mcp-manager"
        assert "local" in patch[0]["config"]["servers"]
        generated = workspace.path
    finally:
        workspace.cleanup()
    assert workspace.path is None
    assert not generated.exists()


def test_resolve_patches_without_specs_keeps_only_user_patches(tmp_path: Path) -> None:
    workspace = McpPatchWorkspace()
    patches = resolve_patches(
        workspace, profile="sdk", user_patches=[str(tmp_path / "p.yml")], specs=[]
    )
    assert patches == (str((tmp_path / "p.yml").resolve()),)
    assert workspace.path is None


def test_resolve_patches_rejects_mcp_servers_on_sdk_minimal() -> None:
    workspace = McpPatchWorkspace()
    try:
        with pytest.raises(ConfigurationError, match="sdk-minimal"):
            resolve_patches(
                workspace, profile="sdk-minimal", user_patches=[], specs=[_mcp("local")]
            )
    finally:
        workspace.cleanup()


# ---------------------------------------------------------------------------
# Runtime config resolution
# ---------------------------------------------------------------------------


def test_merged_env_prefers_context_over_config() -> None:
    config = DeepSeekConfig.from_mapping({"env": {"A": "config", "B": "config"}})
    context = _context(env={"B": "context", "C": "context"})
    assert merged_env(config, context) == {"A": "config", "B": "context", "C": "context"}


def test_resolve_dsh_home_requires_explicit_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DSH_HOME", raising=False)
    config = DeepSeekConfig.from_mapping({})
    with pytest.raises(ConfigurationError, match="explicit dsh_home"):
        resolve_dsh_home(config, _context())
    with pytest.raises(ConfigurationError, match="explicit dsh_home"):
        resolve_dsh_home(DeepSeekConfig.from_mapping({"env": {"DSH_HOME": "  "}}), _context())


def test_resolve_dsh_home_precedence_and_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    environment_home = tmp_path / "env-home"
    monkeypatch.setenv("DSH_HOME", str(environment_home))
    config = DeepSeekConfig.from_mapping({})
    assert resolve_dsh_home(config, _context()) == str(environment_home.resolve())
    assert environment_home.is_dir()

    context_home = tmp_path / "context-home"
    resolved = resolve_dsh_home(config, _context(env={"DSH_HOME": str(context_home)}))
    assert resolved == str(context_home.resolve())
    assert context_home.is_dir()

    configured_home = tmp_path / "configured" / "nested-home"
    explicit = DeepSeekConfig.from_mapping({"dsh_home": str(configured_home)})
    assert resolve_dsh_home(explicit, _context()) == str(configured_home.resolve())
    assert configured_home.is_dir()


def test_runtime_kwargs_maps_all_sdk_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DSH_HOME", raising=False)
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    patch = tmp_path / "p.yml"
    config = DeepSeekConfig.from_mapping(
        {
            "dsh_home": str(home),
            "cwd": str(workspace),
            "runtime_cwd": str(runtime_dir),
            "dsh_bin": "dsh-custom",
            "profile": "sdk",
            "env": {"A": "1"},
            "base_url": "https://api.example.test",
            "api_key": "sk-secret-value",
            "initialize_timeout_s": 12.0,
            "request_timeout_s": 34.0,
            "shutdown_timeout_s": 2.0,
            "approval_requests": False,
        }
    )
    kwargs = runtime_kwargs(
        config,
        _context(env={"B": "2"}),
        cwd=str(workspace),
        dsh_home=str(home),
        provider="deepseek-official",
        model="deepseek-v4-flash",
        reasoning_effort="low",
        max_tokens=512,
        patches=[str(patch)],
    )
    assert kwargs == {
        "dsh_home": str(home),
        "cwd": str(workspace),
        "runtime_cwd": str(runtime_dir),
        "profile": "sdk",
        "patches": (str(patch),),
        "env": {"A": "1", "B": "2"},
        "provider": "deepseek-official",
        "model": "deepseek-v4-flash",
        "reasoning_effort": "low",
        "max_tokens": 512,
        "initialize_timeout_seconds": 12.0,
        "request_timeout_seconds": 34.0,
        "shutdown_timeout_seconds": 2.0,
        "approval_requests": False,
        "dsh_bin": "dsh-custom",
        "base_url": "https://api.example.test",
        "api_key": "sk-secret-value",
    }
    defaults = runtime_kwargs(
        DeepSeekConfig.from_mapping({}),
        _context(),
        cwd=str(workspace),
        dsh_home=str(home),
        provider="deepseek-official",
        model="deepseek-v4-flash",
        reasoning_effort=None,
        max_tokens=None,
        patches=[],
    )
    assert defaults["runtime_cwd"] == str(workspace)
    assert defaults["approval_requests"] is True
    assert "dsh_bin" not in defaults
    assert "base_url" not in defaults
    assert "api_key" not in defaults


def test_effective_route_prefers_config_then_checkpoint_then_defaults() -> None:
    empty = DeepSeekConfig.from_mapping({})
    assert effective_route(empty) == ("deepseek-official", "deepseek-v4-flash", None, None)
    saved = {
        "provider": "saved-provider",
        "model": "saved-model",
        "reasoning_effort": "high",
        "max_tokens": 2048,
    }
    assert effective_route(empty, checkpoint_data=saved) == (
        "saved-provider",
        "saved-model",
        "high",
        2048,
    )
    configured = DeepSeekConfig.from_mapping(
        {
            "provider": "config-provider",
            "model": "config-model",
            "reasoning_effort": "low",
            "max_tokens": 64,
        }
    )
    assert effective_route(configured, checkpoint_data=saved) == (
        "config-provider",
        "config-model",
        "low",
        64,
    )
    assert effective_route(empty, checkpoint_data={"max_tokens": "bad"})[3] is None


# ---------------------------------------------------------------------------
# Session planning and checkpoint identity
# ---------------------------------------------------------------------------


def test_plan_session_start_and_resume_paths() -> None:
    plan = plan_session(None, ResumePolicy.NEW)
    assert plan.action == "start"
    assert plan.session_id.startswith("session-")
    assert plan.native_id == plan.session_id

    plan = plan_session(None, ResumePolicy.IF_AVAILABLE)
    assert plan.action == "start"

    with pytest.raises(CheckpointError, match="REQUIRE"):
        plan_session(None, ResumePolicy.REQUIRE)

    checkpoint = _checkpoint("session-native")
    assert plan_session(checkpoint, ResumePolicy.REQUIRE).action == "resume"
    resumed = plan_session(checkpoint, ResumePolicy.IF_AVAILABLE)
    assert (resumed.action, resumed.session_id, resumed.native_id) == (
        "resume",
        "session-native",
        "session-native",
    )
    fresh = plan_session(checkpoint, ResumePolicy.NEW)
    assert fresh.action == "start"
    assert fresh.native_id != "session-native"


def test_plan_session_requires_native_id_for_require() -> None:
    with pytest.raises(CheckpointError, match="native_session_id"):
        plan_session(_checkpoint(None), ResumePolicy.REQUIRE)
    fallback = plan_session(_checkpoint(None), ResumePolicy.IF_AVAILABLE)
    assert fallback.action == "start"
    assert fallback.native_id.startswith("session-")


def test_checkpoint_identity_validation_and_metadata() -> None:
    checkpoint = _checkpoint("session-native", dsh_home="/home/a", profile="sdk")
    validate_checkpoint_identity(checkpoint, dsh_home="/home/a", profile="sdk")
    validate_checkpoint_identity(_checkpoint("session-native"), dsh_home="/home/a", profile="sdk")
    with pytest.raises(ConfigurationError, match="dsh_home"):
        validate_checkpoint_identity(checkpoint, dsh_home="/home/b", profile="sdk")
    with pytest.raises(ConfigurationError, match="profile"):
        validate_checkpoint_identity(checkpoint, dsh_home="/home/a", profile="sdk-minimal")


def test_checkpoint_data_contains_only_safe_session_metadata() -> None:
    data = checkpoint_data(
        dsh_home="/home/a",
        profile="sdk",
        provider="deepseek-official",
        model="deepseek-v4-flash",
        reasoning_effort="high",
        max_tokens=1024,
        cwd="/work",
    )
    assert data == {
        "dsh_home": "/home/a",
        "profile": "sdk",
        "provider": "deepseek-official",
        "model": "deepseek-v4-flash",
        "reasoning_effort": "high",
        "max_tokens": 1024,
        "cwd": "/work",
    }
    minimal = checkpoint_data(
        dsh_home="/home/a",
        profile="sdk",
        provider="deepseek-official",
        model="deepseek-v4-flash",
        reasoning_effort=None,
        max_tokens=None,
        cwd="/work",
    )
    assert "reasoning_effort" not in minimal
    assert "max_tokens" not in minimal
    assert checkpoint_values(None) == {}
    assert checkpoint_values(_checkpoint("s", model="m")) == {"model": "m"}
