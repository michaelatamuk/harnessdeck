<a id="top"></a>

<p align="center">
  <img src="packages/harnessdeck/docs/assets/logo.svg" width="76" height="76" alt="HarnessDeck logo">
</p>

<h1 align="center">HarnessDeck</h1>

<p align="center">
  <strong>One control deck for agent harnesses.</strong>
</p>

<p align="center">
  <a href="#two-layers">Two layers</a> ·
  <a href="packages/harnessdeck/README.md">Core</a> ·
  <a href="packages/harnessdeck-control/README.md">Control</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

HarnessDeck gives you one way to run agents across Claude Code, Codex, DeepSeek, openJiuwen, and ACP. It comes in two layers: use the runtime library directly in your app, or run the management app above it for team workflows.

## Two layers

| Layer | What it is | Use it when |
|---|---|---|
| **[HarnessDeck Core](packages/harnessdeck/README.md)** — `harnessdeck` | Python runtime library: one Runtime API over five harness adapters, with streaming events, host tools, MCP, skills, approvals, and checkpoints. | You are building your own app or product. Embed Core directly and keep your own UI, queue, and storage. |
| **[HarnessDeck Control](packages/harnessdeck-control/README.md)** — `harnessdeck-control` | Management layer above Core: SQLite task queue with priorities/retries and worker pool, cancellation, per-task skills/MCP servers, approval inbox, SSE live events, checkpoints/resume, schedules and webhook triggers, usage/cost totals, optional bearer auth, OpenCode credential import, runnable examples, and a local dashboard/HTTP API. **Local alpha MVP.** | Your team wants a shared control room while still using each member's own harness accounts. |

```text
Your app / team UI
   └─ HarnessDeck Control (optional): tasks, approvals, audit, spend
        └─ HarnessDeck Core: Runtime, sessions, events, tools, checkpoints
             └─ adapters: Claude Code · Codex · DeepSeek · openJiuwen · ACP · mock
```

Core never depends on Control. Control depends on Core's public API only.

## Quick start

From the repository root with Python 3.11+:

```bash
git clone https://github.com/michaelatamuk/harnessdeck.git
cd harnessdeck
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e "packages/harnessdeck[dev]"            # HarnessDeck Core
pip install -e "packages/harnessdeck-control[dev]"    # HarnessDeck Control (optional)
```

Then use Core directly:

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("codex", workspace=".") as session:
        result = await session.run("Summarize this repository.")
        print(result.final_text)


asyncio.run(main())
```

Core also ships a zero-setup deterministic mock harness: `hd run --harness mock "hello harness"`. See the [Core README](packages/harnessdeck/README.md) for harness setup, visuals, examples, and capabilities.

Run the Control dashboard locally:

```bash
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db
# open http://127.0.0.1:8765
```

For shared-token auth, add `--token "..."` (or `HARNESSDECK_CONTROL_TOKEN`). Binding to a non-loopback host without a token is refused, but TLS and multi-user accounts/RBAC are not implemented yet. To reuse DeepSeek credentials from an existing OpenCode config for openJiuwen/DeepSeek, add `--opencode-config path\to\opencode.jsonc` (read at startup; never printed or stored). See the [Control README](packages/harnessdeck-control/README.md) for task recipes, API endpoints, and current limits.

## Repository layout

```text
packages/
  harnessdeck/            # HarnessDeck Core — dist "harnessdeck", CLI hd/hdeck
  harnessdeck-control/    # HarnessDeck Control — dist "harnessdeck-control", CLI hd-control
docs/                     # shared architecture and cross-layer docs
scripts/                  # repo-level checks
.github/workflows/        # core-ci.yml, control-ci.yml
```

## Testing

```bash
# Core (from the repository root)
cd packages/harnessdeck
python -m pytest -p no:logging -q

# Control
cd ../harnessdeck-control
python -m pytest -p no:logging -q

# Boundary check
cd ../..
python scripts/check_boundaries.py
```

## Project status

<p align="center">
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/core-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/core-ci.yml/badge.svg?branch=main" alt="Core CI status"></a>
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml/badge.svg?branch=main" alt="Control CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" alt="License: MIT"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="packages/harnessdeck/README.md#project-status"><img src="https://img.shields.io/badge/status-alpha-F59E0B?style=flat-square" alt="Status: alpha"></a>
</p>

HarnessDeck Core is **v0.1.0 pre-release** (alpha); HarnessDeck Control is a **local v0.1.0 alpha MVP** (single worker, optional shared token, no multi-user accounts yet). Neither package is published to PyPI yet; install from a checkout. APIs may change before 1.0.

## License

MIT © 2026 HarnessDeck contributors. See [LICENSE](LICENSE). Package-specific license files live in each package directory.

<p align="center">
  <sub>One control deck. Any harness. · <a href="#top">Back to top ↑</a></sub>
</p>
