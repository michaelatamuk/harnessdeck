# Contributing to HarnessDeck

HarnessDeck is a two-package repository:

- `packages/harnessdeck` — **HarnessDeck Core** (runtime library, distribution `harnessdeck`)
- `packages/harnessdeck-control` — **HarnessDeck Control** (management layer, distribution `harnessdeck-control`)

Root `docs/` and `scripts/` hold shared docs and repo-level checks.

## Setup

From the repository root with Python 3.11+:

```bash
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e "packages/harnessdeck[dev]"
python -m pip install -e "packages/harnessdeck-control[dev]"
```

Adapter extras can be added as needed, for example
`-e "packages/harnessdeck[dev,openjiuwen]"` or `[dev,claude]`.

## Checks

Run from each package directory unless noted:

```bash
# Core
cd packages/harnessdeck
python -m ruff check src tests examples scripts
python -m mypy --strict src/harnessdeck
python -m pytest -p no:logging -q

# Control
cd ../harnessdeck-control
python -m ruff check src tests examples
python -m mypy --strict src/harnessdeck_control
python -m pytest -p no:logging -q

# Repo root
cd ../..
python scripts/check_boundaries.py
```

## Boundaries

- Core must never import Control.
- Control must import only the public top-level `harnessdeck` API — never
  `harnessdeck.harnesses.*`, adapter internals, or private modules.
- Core must remain usable without Control. Workflow features belong in Control;
  runtime primitives belong in Core.
- CI builds a Core wheel and installs it before testing Control, so Control is
  always validated against the packaged public API.

## Live validation

Core live-validation instructions live at
[`packages/harnessdeck/docs/live-validation.md`](packages/harnessdeck/docs/live-validation.md).
Never store or print credentials in the repository, logs, or result bundles.
