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
