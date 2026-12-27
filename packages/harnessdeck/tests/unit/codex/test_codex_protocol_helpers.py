"""Unit tests for Codex protocol helper functions (no subprocess needed)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from harnessdeck import ConfigurationError, HarnessContext, HarnessTurnError, UserInputResponse
from harnessdeck.core.errors.harness.harness_turn_error import HarnessTurnError as TurnErrorType
from harnessdeck.harnesses.codex.app_server import CodexRpcError, launcher
from harnessdeck.harnesses.codex.config import CodexConfig
from harnessdeck.harnesses.codex.options import (
    build_dynamic_tool_specs,
    build_thread_params,
    build_tool_registry,
    build_turn_input,
)
from harnessdeck.harnesses.codex.requests.auth import normalize_tokens
from harnessdeck.harnesses.codex.requests.user_input import build_protocol_answers
from harnessdeck.harnesses.codex.streaming.error_classifier import (
    classify_codex_error,
    classify_codex_turn_error,
)
from harnessdeck.harnesses.codex.streaming.usage_mapper import usage_from_notification
from harnessdeck.harnesses.codex.support.serialization import (
    content_items_text,
    parse_tool_result_text,
    safe_error_message,
)
from harnessdeck.harnesses.codex.support.versions import check_minimum_version, parse_version


def test_build_thread_start_params_with_instructions_mcp_and_dynamic_tools() -> None:
    config = CodexConfig.from_mapping(
        {
            "sandbox": "workspace-write",
            "approval_policy": "never",
            "model_provider": "openai",
            "base_instructions": "Base prompt.",
            "developer_instructions": "Developer prompt.",
            "config_overrides": {"model_reasoning_summary": "concise"},
            "ephemeral": True,
            "mcp_servers": [
                {
                    "name": "local",
                    "transport": "stdio",
                    "command": ["python", "server.py"],
                    "env": {"K": "V"},
                    "cwd": "/tmp/mcp",
                    "timeout_s": 9,
                },
                {
                    "name": "remote",
                    "transport": "streamable-http",
                    "url": "https://example.test/mcp",
                    "headers": {"X-Key": "value"},
                    "timeout_s": 3,
                },
            ],
        }
    )
    context = HarnessContext(instructions="Host instructions.", workspace=".")
    specs = [{"type": "function", "name": "add"}]
    params = build_thread_params(
        config,
        context,
        "/work",
        action="start",
        model="codex-max",
        tool_specs=specs,
    )
    assert params["cwd"] == "/work"
    assert params["approvalPolicy"] == "never"
    assert params["sandbox"] == "workspace-write"
    assert params["model"] == "codex-max"
    assert params["modelProvider"] == "openai"
    assert params["baseInstructions"] == "Base prompt."
    assert params["developerInstructions"] == "Developer prompt.\n\nHost instructions."
    assert params["ephemeral"] is True
    assert params["dynamicTools"] == specs
    merged = params["config"]
    assert merged["model_reasoning_summary"] == "concise"
    assert merged["mcp_servers"]["local"] == {
        "command": "python",
        "args": ["server.py"],
        "env": {"K": "V"},
        "cwd": "/tmp/mcp",
        "startup_timeout_sec": 9.0,
        "tool_timeout_sec": 9.0,
    }
    assert merged["mcp_servers"]["remote"] == {
        "url": "https://example.test/mcp",
        "http_headers": {"X-Key": "value"},
        "startup_timeout_sec": 3.0,
        "tool_timeout_sec": 3.0,
    }


def test_resume_and_fork_params_omit_dynamic_tools() -> None:
    config = CodexConfig.from_mapping(
        {"ephemeral": True, "thread_source": "harnessdeck-test"}
    )
    context = HarnessContext(instructions="")
    start = build_thread_params(
        config,
        context,
        "/work",
        action="start",
        model=None,
        tool_specs=[{"type": "function", "name": "add"}],
    )
    resume = build_thread_params(
        config,
        context,
        "/work",
        action="resume",
        model=None,
        tool_specs=[{"type": "function", "name": "add"}],
    )
    fork = build_thread_params(
        config,
        context,
        "/work",
        action="fork",
        model=None,
        tool_specs=[{"type": "function", "name": "add"}],
    )
    assert "dynamicTools" in start
    assert start["threadSource"] == "harnessdeck-test"
    assert "dynamicTools" not in resume
    assert "ephemeral" not in resume
    assert "threadSource" not in resume
    assert "dynamicTools" not in fork
    assert fork["ephemeral"] is True
    assert fork["threadSource"] == "harnessdeck-test"
    with pytest.raises(ConfigurationError, match="unknown codex thread action"):
        build_thread_params(config, context, "/work", action="bogus", model=None)


def test_duplicate_mcp_names_across_config_and_context() -> None:
    config = CodexConfig.from_mapping(
        {
            "mcp_servers": [
                {"name": "local", "transport": "stdio", "command": ["python", "a.py"]}
            ]
        }
    )
    context = HarnessContext(
        mcp_servers=(
            __import__("harnessdeck").McpServerSpec.from_mapping(
                {"name": "LOCAL", "transport": "stdio", "command": ["python", "b.py"]}
            ),
        )
    )
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        build_thread_params(config, context, "/work", action="start", model=None)


def test_dynamic_tool_specs_and_registry() -> None:
    from harnessdeck import HostTool

    tool = HostTool(
        name="echo_text",
        description="Echo.",
        input_schema={"properties": {"text": {"type": "string"}}},
        handler=lambda text: text,
    )
    specs = build_dynamic_tool_specs([tool])
    assert specs == [
        {
            "type": "function",
            "name": "echo_text",
            "description": "Echo.",
            "inputSchema": {
                "properties": {"text": {"type": "string"}},
                "type": "object",
            },
        }
    ]
    assert build_tool_registry([tool]) == {"echo_text": tool}
    bad = HostTool(name="bad name", description="", handler=lambda: None)
    with pytest.raises(ConfigurationError, match="host tool name"):
        build_dynamic_tool_specs([bad])
    duplicate = HostTool(name="echo_text", description="", handler=lambda: None)
    with pytest.raises(ConfigurationError, match="duplicate codex host tool name"):
        build_dynamic_tool_specs([tool, duplicate])


def test_build_turn_input_text_attachments_and_errors(tmp_path: Path) -> None:
    image = tmp_path / "picture.png"
    assert build_turn_input("hello") == [{"type": "text", "text": "hello"}]
    parts = build_turn_input(
        {"text": "check this", "images": ["picture.png"]}, cwd=str(tmp_path)
    )
    assert parts == [
        {"type": "text", "text": "check this"},
        {"type": "localImage", "path": str(image.resolve())},
    ]
    parts = build_turn_input(
        [
            "see",
            {"type": "local_image", "path": "picture.png", "detail": "high"},
            {"type": "image", "file_id": "file-123"},
            {"type": "skill", "name": "review", "path": "skills/review/SKILL.md"},
            {"type": "mention", "name": "App", "path": "app://demo"},
        ],
        cwd=str(tmp_path),
    )
    assert parts[0] == {"type": "text", "text": "see"}
    assert parts[1] == {
        "type": "localImage",
        "path": str(image.resolve()),
        "detail": "high",
    }
    assert parts[2] == {"type": "image", "fileId": "file-123"}
    assert parts[3] == {
        "type": "skill",
        "name": "review",
        "path": str((tmp_path / "skills" / "review" / "SKILL.md").resolve()),
    }
    assert parts[4] == {"type": "mention", "name": "App", "path": "app://demo"}
    with pytest.raises(HarnessTurnError) as exc_info:
        build_turn_input({"type": "video", "url": "https://example.test"})
    assert exc_info.value.code == "codex_invalid_input"
    with pytest.raises(HarnessTurnError):
        build_turn_input({"images": [{"type": "image"}]})
    with pytest.raises(HarnessTurnError):
        build_turn_input([{"type": "text"}])


def test_chatgpt_token_normalization_and_validation() -> None:
    assert normalize_tokens(
        {"access_token": "a", "account_id": "acct", "plan_type": "plus"}
    ) == {"accessToken": "a", "chatgptAccountId": "acct", "chatgptPlanType": "plus"}
    assert normalize_tokens(
        {"accessToken": "a", "chatgptAccountId": "acct"}
    ) == {"accessToken": "a", "chatgptAccountId": "acct", "chatgptPlanType": None}
    with pytest.raises(ValueError, match="mapping"):
        normalize_tokens(["not", "a", "mapping"])
    with pytest.raises(ValueError, match="accessToken and chatgptAccountId"):
        normalize_tokens({"accessToken": "a"})
    with pytest.raises(ValueError, match="chatgptPlanType"):
        normalize_tokens({"accessToken": "a", "chatgptAccountId": "acct", "chatgptPlanType": 1})


def test_protocol_answers_map_ids_texts_and_fallback() -> None:
    questions = [
        {"id": "color", "header": "Color", "question": "Which color?"},
        {"id": "size", "header": "Size", "question": "Which size?"},
    ]
    by_text = UserInputResponse(
        request_id="r1", answers={"Which color?": "blue", "size": "large"}
    )
    assert build_protocol_answers(questions, by_text) == {
        "color": {"answers": ["blue"]},
        "size": {"answers": ["large"]},
    }
    by_text_only = UserInputResponse(request_id="r2", text="green")
    assert build_protocol_answers(questions, by_text_only) == {
        "color": {"answers": ["green"]}
    }
    no_questions = UserInputResponse(request_id="r3", text="plain")
    assert build_protocol_answers([], no_questions) == {
        "answer": {"answers": ["plain"]}
    }
    assert build_protocol_answers(questions, UserInputResponse(request_id="r4")) == {}


def test_classify_rpc_and_turn_errors() -> None:
    thread = classify_codex_error(
        CodexRpcError(-32600, "thread not found", {"type": "threadNotFound"})
    )
    assert thread.code == "codex_thread_unavailable"
    assert thread.category == "checkpoint"
    auth = classify_codex_error(CodexRpcError(-32000, "forbidden"), error_info="unauthorized")
    assert auth.code == "codex_auth_error"
    assert classify_codex_error("HTTP 429 rate limit").code == "codex_rate_limited"
    assert classify_codex_error("slow", error_info="usageLimitExceeded").code == "codex_usage_limit"
    assert classify_codex_error("big", error_info="contextWindowExceeded").code == (
        "codex_context_window_exceeded"
    )
    overloaded = classify_codex_turn_error(
        {
            "message": "upstream failed",
            "codexErrorInfo": {"httpConnectionFailed": {"httpStatusCode": 503}},
            "additionalDetails": "try later",
        }
    )
    assert overloaded.code == "codex_provider_unavailable"
    assert overloaded.retryable is True
    assert overloaded.details["codex_error_info"] == {
        "httpConnectionFailed": {"httpStatusCode": 503}
    }
    assert overloaded.details["additional_details"] == "try later"
    assert classify_codex_error(CodexRpcError(-32001, "timed out")).code == "codex_timeout"
    assert classify_codex_error(CodexRpcError(-32601, "nope")).code == "codex_unsupported"
    assert classify_codex_error(RuntimeError("boom")).code == "codex_error"
    timeout = classify_codex_error("bad", code=-32001)
    assert timeout.code == "codex_timeout"


def test_usage_mapper_uses_last_then_cumulative_delta() -> None:
    def params(total: tuple[int, int, int], last: tuple[int, int, int]) -> dict[str, Any]:
        def breakdown(values: tuple[int, int, int]) -> dict[str, int]:
            return {
                "inputTokens": values[0],
                "outputTokens": values[1],
                "totalTokens": values[2],
            }

        return {"tokenUsage": {"total": breakdown(total), "last": breakdown(last)}}

    usage, total = usage_from_notification(params((5, 3, 8), (5, 3, 8)))
    assert (usage.input_tokens, usage.output_tokens, usage.total_tokens) == (5, 3, 8)
    assert total == (5, 3, 8)
    usage, total = usage_from_notification(params((15, 9, 24), (5, 3, 8)), baseline=(5, 3, 8))
    assert (usage.input_tokens, usage.output_tokens, usage.total_tokens) == (10, 6, 16)
    assert total == (15, 9, 24)
    usage, _ = usage_from_notification(params((2, 1, 3), (2, 1, 3)), baseline=(5, 3, 8))
    assert (usage.input_tokens, usage.output_tokens, usage.total_tokens) == (2, 1, 3)
    empty, total = usage_from_notification({})
    assert empty.total_tokens == 0
    assert total is None


def test_version_parsing_and_compatibility() -> None:
    assert parse_version("harnessdeck/0.180.0 (Windows; x86_64)") == (0, 180, 0)
    assert parse_version("weird") is None
    assert check_minimum_version("harnessdeck/0.180.0 (test)") == "0.180.0"
    assert check_minimum_version("harnessdeck/0.181.2 (test)") == "0.181.2"
    assert check_minimum_version("weird") is None
    with pytest.raises(TurnErrorType) as exc_info:
        check_minimum_version("harnessdeck/0.179.9 (test)")
    assert exc_info.value.code == "codex_version_unsupported"


def test_launcher_command_and_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    executable = tmp_path / "codex.exe"
    executable.write_text("", encoding="utf-8")
    config = CodexConfig.from_mapping(
        {
            "codex_bin": str(executable),
            "env": {"FROM_CONFIG": "1", "SHARED": "config"},
            "codex_home": str(tmp_path / "home"),
        }
    )
    assert launcher.build_command(config) == [
        str(executable),
        "app-server",
        "--listen",
        "stdio://",
    ]
    env = launcher.build_env(config, {"FROM_CONTEXT": "1", "SHARED": "context"})
    assert env["FROM_CONFIG"] == "1"
    assert env["FROM_CONTEXT"] == "1"
    assert env["SHARED"] == "context"
    assert env["CODEX_HOME"] == str((tmp_path / "home").resolve())
    monkeypatch.setenv("HARNESSDECK_LAUNCHER_PARENT", "kept")
    assert launcher.build_env(config)["HARNESSDECK_LAUNCHER_PARENT"] == "kept"
    with pytest.raises(ConfigurationError, match="codex executable not found"):
        launcher.resolve_codex_bin(str(tmp_path / "missing.exe"))
    with pytest.raises(ConfigurationError, match="codex executable not found on PATH"):
        launcher.resolve_codex_bin("definitely-not-a-real-codex-binary-xyz")


def test_serialization_secret_redaction_and_tool_text() -> None:
    message = safe_error_message("failed with sk-abcdefghijklmnop api_key=secret " + ("x" * 700))
    assert "sk-abcdefghijklmnop" not in message
    assert "secret" not in message
    assert len(message) <= 500
    assert message.endswith("...")
    assert content_items_text([{"type": "inputText", "text": "9"}]) == "9"
    assert parse_tool_result_text([{"type": "inputText", "text": "9"}]) == 9
    assert parse_tool_result_text([{"type": "inputText", "text": "plain"}]) == "plain"
    assert parse_tool_result_text([]) == ""
