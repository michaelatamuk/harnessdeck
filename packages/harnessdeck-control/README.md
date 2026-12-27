<a id="top"></a>

<p align="center">
  <img src="../harnessdeck/docs/assets/logo.svg" width="72" height="72" alt="HarnessDeck logo">
</p>

<h1 align="center">HarnessDeck Control</h1>

<p align="center">
  <strong>Ship agent workflows without building the plumbing.</strong>
</p>

<p align="center">
  Task queue · approvals · checkpoints · retries · schedules · webhooks — for Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock. API-first for Python and HTTP, with a local dashboard included.
</p>

<p align="center">
  <a href="#what-you-can-do">What you can do</a> ·
  <a href="#features">Features</a> ·
  <a href="#the-extra-approvals">Approvals</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#build-with-control">Build with Control</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#the-dashboard">Dashboard</a> ·
  <a href="#reference">Reference</a>
</p>

<p align="center">
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml/badge.svg?branch=main" alt="Control CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" alt="License: MIT"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#status-and-limits"><img src="https://img.shields.io/badge/status-local_alpha-F59E0B?style=flat-square" alt="Status: local alpha"></a>
</p>

HarnessDeck Control is the optional task layer above [HarnessDeck Core](../harnessdeck/README.md). Core runs the agents; Control runs the work around them — tasks saved in SQLite, concurrent workers, approvals, checkpoints, schedules, webhooks, and live events.

> [!NOTE]
> **Local alpha (v0.1.0).** One local process, one SQLite file, no TLS or accounts yet — keep it on localhost.

## What you can do

<p align="center">
  <img src="docs/assets/control-use-cases.svg" alt="Four things you can do with Control: run a nightly review on a schedule; turn a helpdesk or app webhook into an agent task for ticket triage; checkpoint long-running work and resume it later; and build your own console on the HTTP and Python API." width="100%">
</p>

## Features

- **Task queue + workers** — SQLite-backed queue, 1–32 workers (default 2), priority `-1000..1000`, automatic retries (`max_attempts` 1–10), cancellation.
- **Approvals** — allow or deny tool calls from code or the dashboard; pending approvals persist in SQLite, and expired or denied calls fail closed.
- **Checkpoints + resume** — a checkpoint is saved after each successful turn; resume any finished task with an optional new prompt.
- **Automations** — fixed-interval schedules (pause, resume, run now) and webhook triggers.
- **Skills + MCP per task** — attach portable skills and stdio/HTTP MCP servers to individual tasks.
- **Live events + usage** — SSE stream and persisted audit history; tokens, harness-reported cost, and duration per task.
- **Auth + credentials** — optional shared bearer token; harness accounts stay native; optional OpenCode DeepSeek import stays in the process environment only.

## The extra: approvals

<p align="center">
  <img src="docs/assets/control-approvals.svg" alt="Approvals in Control: an agent calls a tool, the task pauses with the approval saved, you decide in code or in the dashboard, allow continues the turn, deny means nothing runs." width="100%">
</p>

Approvals are what make Control more than a task queue: when an agent wants to run a risky tool, the task pauses, the request is saved, and you decide from code or the dashboard. Allow and the turn continues; deny and nothing runs. It works across every harness, including native approval requests.

## Quick start

From the repository root, with Python 3.11+:

```bash
git clone https://github.com/michaelatamuk/harnessdeck.git
cd harnessdeck
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e "packages/harnessdeck[dev]"
pip install -e "packages/harnessdeck-control[dev]"
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db --workers 2
```

Open <http://127.0.0.1:8765> for the dashboard, or call `http://127.0.0.1:8765/api/*`. The default database is `~/.harnessdeck/control.db`; `--db` overrides it, and `--workers` accepts 1–32 (default 2).

Try a task on the built-in `mock` harness (no credentials):

```bash
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "remember cobalt", "harness": "mock", "workspace": "."}'
```

Mock recipes: `hello control` (plain turn) · `remember cobalt` (save a checkpoint, then **Resume** with `recall`) · `tool:deploy {"approval": true, "target": "staging"}` (asks for approval).

Real harnesses work the same way as Core — install and sign in once (see [Supported harnesses](../harnessdeck/README.md#supported-harnesses)). Control never stores harness credentials. Optional: read a DeepSeek provider from your [OpenCode config](docs/reference.md#reuse-deepseek-credentials-from-opencode) at startup.

## Build with Control

Control is API-first: everything the dashboard can do is available over HTTP and Python, plus the things a UI should not do — batch submissions, policy-driven approvals, event streams into your own tooling, and in-process embedding.

```python
import asyncio

from harnessdeck_control import ControlService, TaskRequest


async def main() -> None:
    service = ControlService(".harnessdeck/control.db", workers=2)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="remember cobalt", harness="mock", workspace=".")
        )
        done = await service.wait_for_task(task.id)
        print(done.status, done.result_text)
    finally:
        await service.stop()


asyncio.run(main())
```

From HTTP, the common calls are `POST /api/tasks` to submit work, `GET /api/events/stream` for live events, `POST /api/approvals/{id}/resolve` to allow or deny, `POST /api/tasks/{id}/resume` to continue from a checkpoint, and `/api/schedules` or `/api/hooks/{id}` to start work automatically. `ControlServer` starts the HTTP API and dashboard from Python. [All endpoints](docs/reference.md#http-api).

## How it works

<p align="center">
  <img src="docs/assets/control-overview.svg" alt="HarnessDeck Control sits above HarnessDeck Core. Control is usable from a dashboard, HTTP API, or Python API and provides a task queue, workers, approvals, checkpoints, automations, and live events in one SQLite file; Core provides one Runtime API over Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock." width="100%">
</p>

Control owns the work: tasks, queue, workers, approvals, schedules, and their history in one SQLite database. Core owns the runtime across harnesses. Control calls Core's public API only — Core never imports Control.

## The dashboard

<p align="center">
  <img src="docs/assets/control-dashboard.png" alt="HarnessDeck Control dashboard with Board and Automations tabs, a task queue with priorities and retries, a live run showing queued, running, tool started, and approval needed events, and a Needs you approval card allowing or denying deploy(staging)." width="100%">
</p>

The included local console — one client of the same HTTP API. Watch runs, answer approvals, and manage schedules and webhooks; drive Control from Python or HTTP in your own product.

## Examples

Runnable scripts in [`examples/`](examples/README.md): [`quickstart`](examples/quickstart.py) · [`checkpoints`](examples/checkpoint_resume.py) · [`approvals`](examples/approvals.py) · [`automations`](examples/automations.py) · [`skills + MCP`](examples/skills_mcp.py) · [`dashboard demo`](examples/dashboard_demo.py) · [`HTTP client`](examples/http_client.py).

## Reference

[Reference](docs/reference.md) — CLI flags, HTTP endpoints, credentials, automations, package layout, recovery, and limits · [Examples](examples/README.md) · [Two-layer architecture](../../docs/architecture.md) · [HarnessDeck Core](../harnessdeck/README.md)

## Status and limits

**Local alpha MVP (v0.1.0).** Localhost only for now: no TLS, accounts, roles, distributed workers, cron/timezone schedules, retry backoff, or webhook signatures; shared bearer token only. [Full list](docs/reference.md#not-yet-included).

## License

MIT. See [LICENSE](LICENSE).

<p align="center">
  <sub><a href="../../README.md">← Back to HarnessDeck</a> · <a href="#top">Back to top ↑</a></sub>
</p>
