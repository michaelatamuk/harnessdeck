"""Checkpoint store path resolution and fingerprints for openJiuwen."""

from __future__ import annotations

import hashlib
from pathlib import Path

from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.checkpoint import Checkpoint
from ..support.constants import CHECKPOINT_STORE_KIND, DEFAULT_CHECKPOINT_DB


def normalize_checkpoint_db_path(value: str) -> str:
    """Return an absolute SQLite path, rejecting unsupported in-memory stores."""

    raw = value.strip()
    if not raw:
        raise ConfigurationError("checkpoint_db_path must be a non-empty string when provided")
    if raw == ":memory:":
        raise ConfigurationError(
            "in-memory SQLite is not supported for openjiuwen checkpoints; use a file path"
        )
    path = Path(raw).expanduser()
    if not path.name.lower().endswith(".db"):
        path = path.with_name(f"{path.name}.db")
    return str(path.resolve())


def checkpoint_db_fingerprint(db_path: str) -> str:
    """Fingerprint the effective store path without storing the path in checkpoints."""

    return hashlib.sha256(db_path.encode("utf-8")).hexdigest()


def resolve_checkpoint_db_path(configured: str | None, resume: Checkpoint | None) -> str:
    """Resolve the store path without ever following a path from checkpoint data."""

    chosen = (
        normalize_checkpoint_db_path(configured)
        if configured is not None
        else normalize_checkpoint_db_path(str(DEFAULT_CHECKPOINT_DB))
    )
    if resume is None:
        return chosen
    data = resume.data
    saved_store = data.get("checkpoint_store")
    if saved_store is not None and saved_store != CHECKPOINT_STORE_KIND:
        raise CheckpointError("checkpoint was created with a different checkpoint store")
    saved_fingerprint = data.get("checkpoint_store_fingerprint")
    legacy_path = data.get("checkpoint_db_path")
    if saved_fingerprint is not None:
        if not isinstance(saved_fingerprint, str) or not saved_fingerprint:
            raise CheckpointError("checkpoint store fingerprint is invalid")
        if checkpoint_db_fingerprint(chosen) != saved_fingerprint:
            if configured is None:
                raise CheckpointError(
                    "checkpoint was created with a different checkpoint store; "
                    "configure checkpoint_db_path to resume it"
                )
            raise CheckpointError("checkpoint was created with a different checkpoint_db_path")
        return chosen
    if legacy_path is not None:
        if not isinstance(legacy_path, str) or not legacy_path.strip():
            raise CheckpointError("checkpoint store path is invalid")
        try:
            legacy = normalize_checkpoint_db_path(legacy_path)
        except ConfigurationError:
            raise CheckpointError("checkpoint store path is invalid") from None
        if legacy != chosen:
            raise CheckpointError(
                "checkpoint was created with a different checkpoint_db_path; "
                "configure checkpoint_db_path explicitly"
            )
    return chosen


__all__ = [
    "checkpoint_db_fingerprint",
    "normalize_checkpoint_db_path",
    "resolve_checkpoint_db_path",
]
