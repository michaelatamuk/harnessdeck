"""Hardening tests for openJiuwen checkpoints, errors, logging, and concurrency."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("openjiuwen")

import harnessdeck.harnesses.openjiuwen.checkpoint.pool as checkpoint_pool_module
from harnessdeck import (
    Checkpoint,
    CheckpointError,
    ConfigurationError,
    HarnessInput,
    HarnessState,
    ResumePolicy,
    TurnPhase,
)
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from harnessdeck.harnesses.openjiuwen.checkpoint import checkpoint_db_fingerprint
from harnessdeck.harnesses.openjiuwen.support.constants import CHECKPOINT_STORE_KIND
from tests.contract.helpers import collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for


def _required_checkpoint(db_path: str, session_id: str) -> Checkpoint:
    return Checkpoint(
        harness="openjiuwen",
        harness_version="0.1.0",
        agent_id="agent-hardening",
        host_session_id="host-hardening",
        native_session_id=session_id,
        sequence=1,
        data={
            "checkpoint_store": CHECKPOINT_STORE_KIND,
            "checkpoint_store_fingerprint": checkpoint_db_fingerprint(db_path),
        },
    )


def _required_context(checkpoint: Checkpoint) -> Any:
    return context_for(
        agent_id="agent-hardening",
        host_session_id="host-hardening",
        checkpoint=checkpoint,
        resume_policy=ResumePolicy.REQUIRE,
    )


@pytest.mark.parametrize(
    ("prompt", "code", "category", "retryable"),
    [
        ("please auth-401", "openjiuwen_auth_error", "authentication", False),
        ("please auth-403", "openjiuwen_auth_error", "authorization", False),
        ("please rate-429", "openjiuwen_rate_limited", "rate_limit", True),
        ("please server-500", "openjiuwen_provider_unavailable", "provider", True),
    ],
)
async def test_provider_failures_are_classified_safely(
    fake_openai: FakeOpenAIServer,
    prompt: str,
    code: str,
    category: str,
    retryable: bool,
) -> None:
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, max_iterations=2))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput(prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        error = terminal.result.error
        assert error.code == code, error
        assert error.category == category
        assert error.retryable is retryable
        assert "test-key" not in error.message
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_require_missing_checkpoint_store_fails_before_startup(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    db = str((tmp_path / "missing.db").resolve())
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, checkpoint_db_path=db))
    checkpoint = _required_checkpoint(db, "missing-native-session")
    with pytest.raises(CheckpointError, match="does not exist"):
        await harness.start(_required_context(checkpoint))
    assert harness.state is HarnessState.NEW
    await harness.stop()


async def test_require_corrupt_checkpoint_store_fails_before_startup(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    db = str((tmp_path / "corrupt.db").resolve())
    Path(db).write_bytes(b"not a sqlite database at all")
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, checkpoint_db_path=db))
    checkpoint = _required_checkpoint(db, "native-session")
    with pytest.raises(CheckpointError, match="corrupt"):
        await harness.start(_required_context(checkpoint))
    assert harness.state is HarnessState.NEW
    await harness.stop()


async def test_require_missing_session_in_valid_store_fails_before_startup(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    db = str((tmp_path / "existing.db").resolve())
    connection = sqlite3.connect(db)
    try:
        connection.execute("CREATE TABLE kv_store (key TEXT PRIMARY KEY, value TEXT)")
        connection.execute(
            "INSERT INTO kv_store (key, value) VALUES (?, ?)",
            ("some-other-session:agent:agent-hardening:agent_state_blobs", "value"),
        )
        connection.commit()
    finally:
        connection.close()
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, checkpoint_db_path=db))
    checkpoint = _required_checkpoint(db, "missing-native-session")
    with pytest.raises(CheckpointError, match="not present"):
        await harness.start(_required_context(checkpoint))
    assert harness.state is HarnessState.NEW
    await harness.stop()


async def test_unicode_checkpoint_path_round_trip(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    db = str((tmp_path / "проверка" / "存储.db").resolve())
    config = config_for(fake_openai, checkpoint_db_path=db)
    first = OpenJiuwenAdapter().create(config)
    first_context = context_for(agent_id="unicode-agent", host_session_id="unicode-host")
    await first.start(first_context)
    try:
        receipt = await first.send(HarnessInput("unicode first question"))
        assert terminal_of(await collect_turn(first, receipt.turn_id, timeout=20)).phase is TurnPhase.FINISHED
        checkpoint = await first.export_checkpoint()
        assert checkpoint is not None
    finally:
        await first.stop()

    second = OpenJiuwenAdapter().create(config)
    await second.start(
        context_for(
            agent_id="unicode-agent",
            host_session_id="unicode-host",
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE,
        )
    )
    try:
        receipt = await second.send(HarnessInput("unicode second question"))
        terminal = terminal_of(await collect_turn(second, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        request = fake_openai.state.requests[-1]
        rendered = " ".join(str(message.get("content", "")) for message in request["messages"])
        assert "unicode first question" in rendered
    finally:
        await second.stop()


async def test_proxy_bypass_for_loopback_is_respected(
    fake_openai: FakeOpenAIServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, max_iterations=2))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("hello through NO_PROXY"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED, terminal.result
    finally:
        await harness.stop()


async def test_multiple_harnesses_share_runner_and_sqlite_store(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    shared_db = str(tmp_path / "shared.db")
    config = config_for(fake_openai, checkpoint_db_path=shared_db)
    first = OpenJiuwenAdapter().create(config)
    second = OpenJiuwenAdapter().create(config)
    await first.start(context_for(agent_id="shared-one", host_session_id="shared-host"))
    await second.start(context_for(agent_id="shared-two", host_session_id="shared-host"))
    try:
        assert first.native_session_id != second.native_session_id

        async def _turn(harness: Any, text: str) -> Any:
            receipt = await harness.send(HarnessInput(text))
            return terminal_of(await collect_turn(harness, receipt.turn_id, timeout=30))

        first_terminal, second_terminal = await asyncio.gather(
            _turn(first, "first concurrent question"),
            _turn(second, "second concurrent question"),
        )
        assert first_terminal.phase is TurnPhase.FINISHED
        assert second_terminal.phase is TurnPhase.FINISHED
        assert first.state is HarnessState.IDLE
        assert second.state is HarnessState.IDLE
    finally:
        await first.stop()
        await second.stop()


async def test_logging_is_routed_and_contains_no_secrets(
    fake_openai: FakeOpenAIServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    log_dir = tmp_path / "oj-logs"
    secret_key = "sk-secret-log-test-123"
    secret_header = "header-secret-value"
    harness = OpenJiuwenAdapter().create(
        config_for(
            fake_openai,
            api_key=secret_key,
            custom_headers={"X-Tenant-Secret": secret_header},
            log_dir=str(log_dir),
            console_logs=False,
            checkpoint_db_path=str(tmp_path / "log-checkpoints.db"),
        )
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("hello logging"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert secret_key not in repr(checkpoint)
        assert secret_key not in repr(events)
        assert secret_header not in repr(events)
    finally:
        await harness.stop()

    assert not (work / "logs").exists()
    log_files = [path for path in log_dir.rglob("*") if path.is_file()]
    assert log_files, "expected openJiuwen file logs under the configured log_dir"
    combined = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in log_files)
    assert secret_key not in combined
    assert secret_header not in combined


async def test_default_logging_does_not_create_cwd_logs_directory(
    fake_openai: FakeOpenAIServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, checkpoint_db_path=str(tmp_path / "quiet-checkpoints.db"))
    )
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("hello quiet logs"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
    finally:
        await harness.stop()
    assert not (work / "logs").exists()


async def test_checkpointer_is_disposed_when_harness_stops(
    fake_openai: FakeOpenAIServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[Any] = []
    original = checkpoint_pool_module.dispose_checkpointer

    async def _spy(checkpointer: Any) -> None:
        captured.append(checkpointer)
        await original(checkpointer)

    monkeypatch.setattr(checkpoint_pool_module, "dispose_checkpointer", _spy)
    harness = OpenJiuwenAdapter().create(config_for(fake_openai))
    await harness.start(context_for())
    receipt = await harness.send(HarnessInput("hello disposal"))
    assert terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20)).phase is TurnPhase.FINISHED
    await harness.stop()
    assert captured and captured[-1] is not None


def _write_self_signed_cert(tmp_path: Path) -> tuple[str, str]:
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.datetime.now(datetime.UTC)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1")), x509.DNSName("localhost")]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    key_path = tmp_path / "tls-key.pem"
    cert_path = tmp_path / "tls-cert.pem"
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return str(cert_path), str(key_path)


async def test_tls_custom_ca_and_verification_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("cryptography")
    cert_path, key_path = _write_self_signed_cert(tmp_path)
    with FakeOpenAIServer(ssl_certfile=cert_path, ssl_keyfile=key_path) as server:
        server.checkpoint_db = str(tmp_path / "tls-ca.db")
        if hasattr(os, "O_NOFOLLOW"):
            # openJiuwen confines custom CA files to SAFE_CERT_DIR.
            monkeypatch.setenv("SAFE_CERT_DIR", str(tmp_path))
            good_config = config_for(server, verify_ssl=True, ssl_cert=cert_path)
        else:
            with pytest.raises(ConfigurationError, match="ssl_cert is not supported"):
                OpenJiuwenAdapter().create(config_for(server, verify_ssl=True, ssl_cert=cert_path))
            # The documented workaround uses the standard Python CA bundle env.
            monkeypatch.setenv("SSL_CERT_FILE", cert_path)
            good_config = config_for(server, verify_ssl=True, ssl_cert=None)
        good = OpenJiuwenAdapter().create(good_config)
        await good.start(context_for())
        try:
            receipt = await good.send(HarnessInput("hello tls ca"))
            terminal = terminal_of(await collect_turn(good, receipt.turn_id, timeout=30))
            assert terminal.phase is TurnPhase.FINISHED, terminal.result
        finally:
            await good.stop()
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)

        server.checkpoint_db = str(tmp_path / "tls-insecure.db")
        insecure = OpenJiuwenAdapter().create(config_for(server, verify_ssl=False, ssl_cert=None))
        await insecure.start(context_for(agent_id="insecure-agent"))
        try:
            receipt = await insecure.send(HarnessInput("hello tls insecure"))
            terminal = terminal_of(await collect_turn(insecure, receipt.turn_id, timeout=30))
            assert terminal.phase is TurnPhase.FINISHED, terminal.result
        finally:
            await insecure.stop()

        server.checkpoint_db = str(tmp_path / "tls-rejected.db")
        rejected = OpenJiuwenAdapter().create(
            config_for(
                server,
                api_key="rejected-test-key",
                verify_ssl=True,
                ssl_cert=None,
            )
        )
        await rejected.start(context_for(agent_id="rejected-agent"))
        try:
            receipt = await rejected.send(HarnessInput("hello tls rejected"))
            terminal = terminal_of(await collect_turn(rejected, receipt.turn_id, timeout=30))
            assert terminal.phase is TurnPhase.FAILED
            assert terminal.result is not None and terminal.result.error is not None
            assert "test-key" not in terminal.result.error.message
        finally:
            await rejected.stop()


async def test_cross_process_checkpoint_resume(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    repo = Path(__file__).resolve().parents[4]
    worker = repo / "tests" / "integration" / "fixtures" / "openjiuwen_checkpoint_worker.py"
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(repo / "src") + (os.pathsep + existing if existing else "")
    workdir = tmp_path / "worker-cwd"
    workdir.mkdir()
    db = str(tmp_path / "cross-process.db")
    checkpoint_file = tmp_path / "checkpoint.json"

    def _run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(worker), *args],
            cwd=str(workdir),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    created = _run(
        "--mode", "create",
        "--db", db,
        "--api-base", fake_openai.base_url,
        "--prompt", "Remember cross-process token CROSS-777.",
        "--checkpoint-out", str(checkpoint_file),
        "--result-out", str(tmp_path / "create-result.txt"),
    )
    assert created.returncode == 0, created.stderr
    raw = json.loads(checkpoint_file.read_text(encoding="utf-8"))
    assert raw["data"]["checkpoint_store"] == CHECKPOINT_STORE_KIND
    assert raw["data"]["checkpoint_store_fingerprint"]
    assert db not in checkpoint_file.read_text(encoding="utf-8")

    resumed = _run(
        "--mode", "resume",
        "--db", db,
        "--api-base", fake_openai.base_url,
        "--prompt", "What token did I give you?",
        "--checkpoint-in", str(checkpoint_file),
        "--result-out", str(tmp_path / "resume-result.txt"),
    )
    assert resumed.returncode == 0, resumed.stderr
    request = fake_openai.state.requests[-1]
    rendered = " ".join(str(message.get("content", "")) for message in request["messages"])
    assert "CROSS-777" in rendered
    assert not (workdir / "logs").exists()
