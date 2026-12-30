# Repo-level scripts

## `check_boundaries.py`

Checks package boundaries:

- HarnessDeck Core never imports HarnessDeck Control.
- HarnessDeck Control imports only the public top-level `harnessdeck` API.

```bash
python scripts/check_boundaries.py
```

Core-specific scripts such as `live_validate.py` live in
[`packages/harnessdeck/scripts/`](../packages/harnessdeck/scripts/README.md).

## `check_release.py`

Static release-metadata check (no publishing): verifies package names, pyproject/source
version parity, README/license presence, and the Control → Core version constraint.

```bash
python scripts/check_release.py
```

## `check_wheels.py`

Clean-wheel release smoke test (no publishing, no credentials): builds the Core and
Control wheels into a temporary directory, creates a fresh virtual environment, installs
Core alone to verify imports and the `hd` CLI (including the mock harness), then installs
Control from the local wheelhouse and verifies imports, packaged web assets, and
`hd-control --version`.

```bash
python scripts/check_wheels.py
```
