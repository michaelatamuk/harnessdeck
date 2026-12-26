"""MCP integration tests for the openJiuwen adapter: stdio, HTTP, cleanup."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck import (
    ConfigurationError,
    HarnessInput,
    HarnessState,
    HarnessTurnError,
    LifecyclePhase,
    McpServerSpec,
    Runtime,
    ToolEvent,
    TurnPhase,
    default_registry,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from tests.contract.helpers import assert_turn_invariants, collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for

_FIXTURES = Path(__file__).resolve().parent.parent.parent / "fixtures"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_port(port: int, process: subprocess.Popen[Any], timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            stderr = process.stderr.read() if process.stderr is not None else ""
            raise RuntimeError(f"MCP HTTP fixture exited early: {stderr}")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.25)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise TimeoutError(f"MCP HTTP fixture did not open port {port}")


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return str(pid) in result.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


async def _wait_dead(pid: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        await asyncio.sleep(0.1)
    return not _pid_alive(pid)


def _stdio_server(
    script: Path,
    *,
    name: str = "fixture",
    env: dict[str, str] | None = None,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    return {
        "name": name,
        "transport": "stdio",
        "command": [sys.executable, str(script)],
        "env": env or {},
        "timeout_s": timeout_s,
    }


@pytest.fixture
def http_mcp() -> Iterator[dict[str, Any]]:
    port = _free_port()
    token = "harnessdeck-http-test-token"
    script = _FIXTURES / "mcp_http_fixture_server.py"
    process = subprocess.Popen(
        [sys.executable, str(script), "--port", str(port), "--token", token],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_port(port, process)
        yield {"url": f"http://127.0.0.1:{port}/mcp", "token": token}
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


async def test_mcp_stdio_process_is_terminated_on_close(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    pid_file = tmp_path / "mcp.pid"
    server = _stdio_server(
        _FIXTURES / "mcp_fixture_server.py",
        env={"HARNESSDECK_MCP_PID_FILE": str(pid_file)},
    )
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, mcp_servers=[server]))
    await harness.start(context_for())
    try:
        assert pid_file.is_file(), "MCP stdio child did not record its PID"
        pid = int(pid_file.read_text(encoding="utf-8"))
        assert _pid_alive(pid)
    finally:
        await harness.stop()
    assert await _wait_dead(pid), "MCP stdio child process survived harness.stop()"


async def test_mcp_stdio_failure_cleans_up_already_mounted_server(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    pid_file = tmp_path / "first.pid"
    good = _stdio_server(
        _FIXTURES / "mcp_fixture_server.py",
        env={"HARNESSDECK_MCP_PID_FILE": str(pid_file)},
    )
    bad = {
        "name": "bad",
        "transport": "stdio",
        "command": [sys.executable, "-c", "import sys; sys.exit(3)"],
        "timeout_s": 5,
    }
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, mcp_servers=[good, bad])
    )
    with pytest.raises(HarnessTurnError) as excinfo:
        await harness.start(context_for())
    assert excinfo.value.code == "openjiuwen_mcp_mount_failed"
    assert harness.state is HarnessState.NEW
    if pid_file.is_file():
        pid = int(pid_file.read_text(encoding="utf-8"))
        assert await _wait_dead(pid), "first MCP server leaked after second server failed"
    await harness.stop()


async def test_mcp_stdio_handshake_timeout_is_cleaned_up(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    pid_file = tmp_path / "slow.pid"
    script = (
        "import os, time; "
        f"open({str(pid_file)!r}, 'w').write(str(os.getpid())); "
        "time.sleep(30)"
    )
    slow = {
        "name": "slow",
        "transport": "stdio",
        "command": [sys.executable, "-c", script],
        "timeout_s": 1,
    }
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, mcp_servers=[slow]))
    started = time.monotonic()
    with pytest.raises(HarnessTurnError) as excinfo:
        await harness.start(context_for())
    elapsed = time.monotonic() - started
    assert excinfo.value.code == "openjiuwen_mcp_mount_failed"
    assert elapsed < 15, f"handshake timeout took too long: {elapsed:.1f}s"
    assert harness.state is HarnessState.NEW
    if pid_file.is_file():
        pid = int(pid_file.read_text(encoding="utf-8"))
        assert await _wait_dead(pid), "timed-out MCP server process leaked"
    await harness.stop()


def test_mcp_duplicate_server_names_are_rejected_before_start(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    first_pid = tmp_path / "dup1.pid"
    second_pid = tmp_path / "dup2.pid"
    servers = [
        _stdio_server(
            _FIXTURES / "mcp_fixture_server.py",
            name="fixture",
            env={"HARNESSDECK_MCP_PID_FILE": str(first_pid)},
        ),
        _stdio_server(
            _FIXTURES / "mcp_fixture_server.py",
            name="fixture",
            env={"HARNESSDECK_MCP_PID_FILE": str(second_pid)},
        ),
    ]
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        OpenJiuwenAdapter().create(config_for(fake_openai, mcp_servers=servers))
    assert not first_pid.exists()
    assert not second_pid.exists()


async def test_mcp_http_streamable_round_trip_with_auth(
    http_mcp: dict[str, Any], fake_openai: FakeOpenAIServer
) -> None:
    server = McpServerSpec.from_mapping(
        {
            "name": "httpfixture",
            "transport": "streamable-http",
            "url": http_mcp["url"],
            "headers": {"Authorization": f"Bearer {http_mcp['token']}"},
            "timeout_s": 20,
        }
    )
    runtime = Runtime(default_registry(load_entry_points=False))
    async with await runtime.open(
        "openjiuwen",
        agent_name="openjiuwen-mcp-http",
        workspace=".",
        instructions="You are a test agent for HarnessDeck.",
        config=config_for(fake_openai, max_iterations=5),
        mcp_servers=[server],
    ) as session:
        receipt = await session.send(
            HarnessInput("Use the mcp fixture tool to add 10 and 20. Reply with just the number.")
        )
        events = await collect_turn(session.harness, receipt.turn_id, timeout=40)
        assert_turn_invariants(events, receipt.turn_id)
        tools = [envelope.payload for envelope in events if isinstance(envelope.payload, ToolEvent)]
        add_tools = [tool for tool in tools if "add" in tool.name.lower()]
        assert any(tool.phase is LifecyclePhase.STARTED for tool in add_tools)
        assert any(tool.phase is LifecyclePhase.COMPLETED for tool in add_tools)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
        assert terminal.result is not None and terminal.result.final_text == "MCP answer is 30."


async def test_mcp_http_wrong_auth_fails_mount(
    http_mcp: dict[str, Any], fake_openai: FakeOpenAIServer
) -> None:
    server = {
        "name": "httpfixture",
        "transport": "streamable-http",
        "url": http_mcp["url"],
        "headers": {"Authorization": "Bearer wrong-token"},
        "timeout_s": 10,
    }
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, mcp_servers=[server]))
    with pytest.raises(HarnessTurnError) as excinfo:
        await harness.start(context_for())
    assert excinfo.value.code == "openjiuwen_mcp_mount_failed"
    assert harness.state is HarnessState.NEW
    await harness.stop()


async def test_mcp_unreachable_http_fails_cleanly(fake_openai: FakeOpenAIServer) -> None:
    port = _free_port()
    server = {
        "name": "unreachable",
        "transport": "streamable-http",
        "url": f"http://127.0.0.1:{port}/mcp",
        "timeout_s": 2,
    }
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, mcp_servers=[server]))
    with pytest.raises(HarnessTurnError) as excinfo:
        await harness.start(context_for())
    assert excinfo.value.code == "openjiuwen_mcp_mount_failed"
    assert harness.state is HarnessState.NEW
    await harness.stop()
