"""Unit tests for openJiuwen checkpoint store trust and validation."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import Checkpoint, CheckpointError, ConfigurationError
from harnessdeck.harnesses.openjiuwen.checkpoint import (
    checkpoint_db_fingerprint,
    dispose_checkpointer,
    ensure_checkpoint_directory,
    normalize_checkpoint_db_path,
    resolve_checkpoint_db_path,
    validate_checkpoint_store,
)
from harnessdeck.harnesses.openjiuwen.support.constants import (
    CHECKPOINT_STORE_KIND,
    DEFAULT_CHECKPOINT_DB,
)


def _checkpoint(data: dict[str, Any]) -> Checkpoint:
    return Checkpoint(
        harness="openjiuwen",
        harness_version="0.1.0",
        agent_id="agent-ckpt",
        host_session_id="host-ckpt",
        native_session_id="native-session",
        sequence=1,
        data=data,
    )


def _fingerprinted(path: str) -> dict[str, Any]:
    return {
        "checkpoint_store": CHECKPOINT_STORE_KIND,
        "checkpoint_store_fingerprint": checkpoint_db_fingerprint(path),
    }


def test_normalize_checkpoint_path_appends_db_suffix(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "store"
    assert normalize_checkpoint_db_path(str(target)) == str((tmp_path / "nested" / "store.db").resolve())
    with_suffix = tmp_path / "store.Db"
    assert normalize_checkpoint_db_path(str(with_suffix)) == str(with_suffix.resolve())
    with pytest.raises(ConfigurationError, match="in-memory"):
        normalize_checkpoint_db_path(":memory:")
    with pytest.raises(ConfigurationError, match="non-empty"):
        normalize_checkpoint_db_path("  ")


def test_resolve_checkpoint_path_without_resume(tmp_path: Path) -> None:
    configured = normalize_checkpoint_db_path(str(tmp_path / "configured.db"))
    assert resolve_checkpoint_db_path(configured, None) == configured
    default = normalize_checkpoint_db_path(str(DEFAULT_CHECKPOINT_DB))
    assert resolve_checkpoint_db_path(None, None) == default


def test_fingerprint_matching_configured_store_is_accepted(tmp_path: Path) -> None:
    db = normalize_checkpoint_db_path(str(tmp_path / "matching"))
    checkpoint = _checkpoint(_fingerprinted(db))
    assert resolve_checkpoint_db_path(db, checkpoint) == db


def test_fingerprint_mismatch_is_rejected_with_configured_store(tmp_path: Path) -> None:
    saved = normalize_checkpoint_db_path(str(tmp_path / "saved.db"))
    configured = normalize_checkpoint_db_path(str(tmp_path / "configured.db"))
    checkpoint = _checkpoint(_fingerprinted(saved))
    with pytest.raises(CheckpointError, match="different checkpoint_db_path"):
        resolve_checkpoint_db_path(configured, checkpoint)


def test_fingerprint_for_non_default_store_requires_explicit_configuration(tmp_path: Path) -> None:
    saved = normalize_checkpoint_db_path(str(tmp_path / "saved.db"))
    checkpoint = _checkpoint(_fingerprinted(saved))
    with pytest.raises(CheckpointError, match="configure checkpoint_db_path"):
        resolve_checkpoint_db_path(None, checkpoint)


def test_fingerprint_for_default_store_resolves_without_configuration() -> None:
    default = normalize_checkpoint_db_path(str(DEFAULT_CHECKPOINT_DB))
    checkpoint = _checkpoint(_fingerprinted(default))
    assert resolve_checkpoint_db_path(None, checkpoint) == default


def test_legacy_checkpoint_path_is_never_followed(tmp_path: Path) -> None:
    legacy_path = normalize_checkpoint_db_path(str(tmp_path / "legacy.db"))
    configured = normalize_checkpoint_db_path(str(tmp_path / "configured.db"))
    checkpoint = _checkpoint(
        {"checkpoint_store": CHECKPOINT_STORE_KIND, "checkpoint_db_path": legacy_path}
    )
    with pytest.raises(CheckpointError, match="different checkpoint_db_path"):
        resolve_checkpoint_db_path(configured, checkpoint)
    with pytest.raises(CheckpointError, match="configure checkpoint_db_path explicitly"):
        resolve_checkpoint_db_path(None, checkpoint)
    matching = _checkpoint(
        {"checkpoint_store": CHECKPOINT_STORE_KIND, "checkpoint_db_path": legacy_path}
    )
    assert resolve_checkpoint_db_path(legacy_path, matching) == legacy_path


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"checkpoint_store": "other.store"}, "different checkpoint store"),
        (
            {"checkpoint_store": CHECKPOINT_STORE_KIND, "checkpoint_store_fingerprint": 5},
            "fingerprint is invalid",
        ),
        (
            {"checkpoint_store": CHECKPOINT_STORE_KIND, "checkpoint_store_fingerprint": ""},
            "fingerprint is invalid",
        ),
        (
            {"checkpoint_store": CHECKPOINT_STORE_KIND, "checkpoint_db_path": ":memory:"},
            "path is invalid",
        ),
        ({"checkpoint_store": CHECKPOINT_STORE_KIND, "checkpoint_db_path": 7}, "path is invalid"),
    ],
)
def test_malformed_checkpoint_store_metadata_is_rejected(
    tmp_path: Path, data: dict[str, Any], message: str
) -> None:
    configured = normalize_checkpoint_db_path(str(tmp_path / "configured.db"))
    with pytest.raises(CheckpointError, match=message):
        resolve_checkpoint_db_path(configured, _checkpoint(data))


def _make_store(path: Path, keys: list[str] | None = None, *, create_table: bool = True) -> None:
    connection = sqlite3.connect(str(path))
    try:
        if create_table:
            connection.execute("CREATE TABLE kv_store (key TEXT PRIMARY KEY, value TEXT)")
            for key in keys or []:
                connection.execute("INSERT INTO kv_store (key, value) VALUES (?, ?)", (key, "x"))
            connection.commit()
    finally:
        connection.close()


def test_validate_checkpoint_store_missing_empty_and_corrupt(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    with pytest.raises(CheckpointError, match="does not exist"):
        validate_checkpoint_store(str(missing), session_id="s", agent_id="a")

    empty = tmp_path / "empty.db"
    empty.write_bytes(b"")
    with pytest.raises(CheckpointError, match="is empty"):
        validate_checkpoint_store(str(empty), session_id="s", agent_id="a")

    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"this is not a sqlite database")
    with pytest.raises(CheckpointError, match="corrupt"):
        validate_checkpoint_store(str(corrupt), session_id="s", agent_id="a")


def test_validate_checkpoint_store_structure_and_session_presence(tmp_path: Path) -> None:
    no_table = tmp_path / "no-table.db"
    connection = sqlite3.connect(str(no_table))
    try:
        connection.execute("CREATE TABLE other (key TEXT)")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(CheckpointError, match="no saved sessions"):
        validate_checkpoint_store(str(no_table), session_id="s", agent_id="a")

    other_session = tmp_path / "other.db"
    _make_store(other_session, ["other-session:agent:a:agent_state_blobs"])
    with pytest.raises(CheckpointError, match="not present"):
        validate_checkpoint_store(str(other_session), session_id="s", agent_id="a")

    valid = tmp_path / "valid.db"
    _make_store(valid, ["s:agent:a:agent_state_blobs"])
    validate_checkpoint_store(str(valid), session_id="s", agent_id="a")


def test_ensure_checkpoint_directory_creates_parent(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "store.db"
    ensure_checkpoint_directory(str(target))
    assert target.parent.is_dir()


async def test_dispose_checkpointer_disposes_engine() -> None:
    disposed: list[str] = []

    class _Engine:
        async def dispose(self) -> None:
            disposed.append("engine")

    class _KvStore:
        engine = _Engine()

    class _Checkpointer:
        _kv_store = _KvStore()

    await dispose_checkpointer(_Checkpointer())
    assert disposed == ["engine"]
    await dispose_checkpointer(None)

    class _Broken:
        async def dispose(self) -> None:
            raise RuntimeError("already broken")

    class _BrokenCheckpointer:
        engine = _Broken()

    await dispose_checkpointer(_BrokenCheckpointer())
