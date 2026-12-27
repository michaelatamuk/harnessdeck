<a id="top"></a>

<p align="center">
  <img src="../harnessdeck/docs/assets/logo.svg" width="72" height="72" alt="HarnessDeck logo">
</p>

<h1 align="center">HarnessDeck Control</h1>

<p align="center">
  <strong>Ship agent workflows without building the plumbing.</strong>
</p>

<p align="center">
  A durable task queue, human approvals, checkpoints, retries, schedules, webhooks, and live events — for agents running on Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock. Built API-first for Python and HTTP, with a local dashboard for the human moments.
</p>

<p align="center">
  <a href="#what-you-can-build">What you can build</a> ·
  <a href="#build-with-control">Build with Control</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#capabilities">Capabilities</a> ·
  <a href="#the-human-approval-dashboard">Dashboard</a> ·
  <a href="#examples">Examples</a> ·
  <a href="#reference">Reference</a>
</p>

<p align="center">
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml/badge.svg?branch=main" alt="Control CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" alt="License: MIT"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#status-and-limits"><img src="https://img.shields.io/badge/status-local_alpha-F59E0B?style=flat-square" alt="Status: local alpha"></a>
</p>

HarnessDeck Control is the optional task layer above [HarnessDeck Core](../harnessdeck/README.md). Core gives you one Runtime API across Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock (a deterministic test harness). Control adds what a real workflow needs: tasks saved in SQLite, concurrent workers, an approval inbox, resumable checkpoints, retries, schedules, webhooks, and a live event stream.

> [!NOTE]
> **Local alpha (v0.1.0).** Control runs in one local process on one SQLite file. It has no TLS, user accounts, or roles yet — keep it bound to localhost.

## What you can build

- **Approval-gated agents.** Let an agent ask before it runs a risky tool; your code can answer through the API (or a person can click **Allow** / **Deny** in the dashboard). Nothing runs until it is approved.
- **Long-running work that survives restarts.** Control saves a checkpoint after each turn. Resume the same session later — even in a new process — with an optional follow-up prompt.
- **Scheduled and event-driven agents.** Run work on a fixed interval, or trigger it from your app, CI, or ticket system through a webhook URL.
- **One queue for every harness.** Submit tasks for Claude Code, Codex, DeepSeek, openJiuwen, ACP, or mock with priorities, automatic retries, cancellation, and a pool of concurrent workers.
- **Agents that follow your playbook.** Attach portable skills and MCP servers to a single task and track tokens, harness-reported cost, and duration.
- **Your own product surface.** Build your own UI, backend, or automation on the same HTTP API — or embed `ControlService` directly in Python.

## Build with Control

Control is API-first. Everything the dashboard can do is available over HTTP and Python — plus the things a UI should not do: batch submissions, policy-driven approvals, event streams into your own tooling, and in-process embedding.

```bash
# Submit a task
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "review this PR", "harness": "codex", "workspace": "."}'

# Follow every task, tool call, and approval need live
curl -N http://127.0.0.1:8765/api/events/stream
```

| You want to… | Use |
|---|---|
| Queue, prioritize, retry, or cancel work | `POST /api/tasks` · `POST /api/tasks/{id}/cancel` · `ControlService` |
| Stream progress into your app | `GET /api/events/stream` (SSE) · `GET /api/events` |
| Decide approvals automatically or from your own UI | `GET /api/approvals` · `POST /api/approvals/{id}/resolve` |
| Resume a previous session | `POST /api/tasks/{id}/resume` |
| Start work from schedules or external events | `/api/schedules` · `/api/hooks/{id}` |
| Run the whole service inside Python | `ControlService`, `ControlServer` |

Full endpoints and payloads: [HTTP API reference](docs/reference.md#http-api).

## How it works

<p align="center">
  <img src="docs/assets/control-overview.svg" alt="HarnessDeck Control sits above HarnessDeck Core. Control is usable from a dashboard, HTTP API, or Python API and provides a task queue, workers, approvals, checkpoints, automations, and live events in one SQLite file; Core provides one Runtime API over Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock." width="100%">
</p>

Control owns the work: tasks, queue, workers, approvals, schedules, and their history in one SQLite database. Core owns the runtime: sessions, events, tools, MCP, skills, and checkpoints across harnesses. Control calls Core's public API only — Core never imports Control.

## Quick start

From the repository root, with Python 3.11+:

```bash
git clone https://github.com/michaelatamuk/harnessdeck.git
cd harnessdeck
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e "packages/harnessdeck[dev]"
pip install -e "packages/harnessdeck-control[dev]"
```

Start it:

```bash
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db --workers 2
```

Open <http://127.0.0.1:8765> for the dashboard, or call the API at `http://127.0.0.1:8765/api/*`. The default database is `~/.harnessdeck/control.db`; `--db` overrides it. `--workers` accepts 1–32 (default 2).

### Try it with no credentials

Pick `mock` in the dashboard, or submit from your terminal:

```bash
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "remember cobalt", "harness": "mock", "workspace": "."}'
```

| Goal | Prompt |
|---|---|
| Plain turn | `hello control` |
| Save a checkpoint, then **Resume** with `recall` | `remember cobalt` |
| Ask for approval, then **Allow** or **Deny** | `tool:deploy {"approval": true, "target": "staging"}` |

`mock` is a deterministic test harness. Real work runs on the Core adapters — install and authenticate a harness the same way as Core (see [Supported harnesses](../harnessdeck/README.md#supported-harnesses)). Control never stores harness credentials. It can optionally read a DeepSeek provider from your [OpenCode config](docs/reference.md#reuse-deepseek-credentials-from-opencode) at startup.

### Or embed it in Python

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

Use `ControlServer` instead to start the HTTP API and dashboard from Python.

## Capabilities

| Capability | What you get |
|---|---|
| **Task queue & workers** | SQLite-backed queue with 1–32 concurrent workers (default 2). Tasks are claimed in priority order, then oldest first. |
| **Priority & retries** | Priority `-1000..1000` (higher first; the UI offers high/normal/low). `max_attempts` runs 1–10 (default 1); failed attempts re-queue automatically (no delay yet). |
| **Approvals** | Pending approvals are saved and shown in the dashboard or returned by the API. Allow continues the turn; deny fails closed; stale approvals expire. |
| **Checkpoints & resume** | A checkpoint is saved after each successful turn. Resume any finished task from its checkpoint with an optional new prompt. |
| **Automations** | Fixed-interval schedules and webhook triggers, with pause/resume, run-now, and auto-pause if a schedule's harness or workspace disappears. |
| **Skills & MCP per task** | Pass `SKILL.md` folders or inline skills and stdio/HTTP MCP servers per task; validated at submit and handed to Core. |
| **Live events & totals** | Persisted events for tasks, tools, approvals, and checkpoints; a live SSE stream; tokens, harness-reported cost, and duration per task. |
| **Auth & credentials** | Optional shared bearer token on `/api/*`. Harness accounts stay native; optional OpenCode DeepSeek import goes into the process environment only — never printed or stored. |

## The human approval dashboard

Included with Control, but not the integration surface. The dashboard is the optional console for the human moments: watch a run, allow or deny a tool call, and manage schedules and webhooks. It is a client of the same HTTP API — useful while developing, and for teams that want a shared place to unblock work. Drive Control from the HTTP or Python API in your own product.

<p align="center">
  <img src="docs/assets/control-dashboard.png" alt="HarnessDeck Control dashboard with Board and Automations tabs, a task queue with priorities and retries, a live run showing queued, running, tool started, and approval needed events, and a Needs you approval card allowing or denying deploy(staging)." width="100%">
</p>

- **Board** — queue tasks (prompt, harness, workspace, priority, retries, skills/MCP), follow the live event stream, and answer approvals in **Needs you**.
- **Automations** — fixed-interval schedules with **Run now** / **Pause** / **Resume**, and webhook triggers with copy-ready URLs.
- **Live by default** — updates arrive over Server-Sent Events with automatic reconnect and a 15-second polling fallback.

## Examples

Runnable scripts live in [`examples/`](examples/README.md):

| Script | What it shows |
|---|---|
| [`quickstart.py`](examples/quickstart.py) | Submit one task, wait, and print its events. |
| [`checkpoint_resume.py`](examples/checkpoint_resume.py) | Save a checkpoint, then resume the same task with a new prompt. |
| [`approvals.py`](examples/approvals.py) | Two concurrent approval-gated tasks: allow staging, deny production. |
| [`automations.py`](examples/automations.py) | Create a schedule and a webhook, trigger both, print their tasks. |
| [`skills_mcp.py`](examples/skills_mcp.py) | Submit a task with an inline skill and a portable MCP server. |
| [`dashboard_demo.py`](examples/dashboard_demo.py) | Seed demo data and serve the dashboard at `http://127.0.0.1:8787`. |
| [`http_client.py`](examples/http_client.py) | Submit and poll a task over HTTP (supports `--token`). |

```bash
# From packages/harnessdeck-control
python examples/quickstart.py
python examples/checkpoint_resume.py
python examples/approvals.py
python examples/automations.py
python examples/skills_mcp.py
python examples/dashboard_demo.py --reset
```

## Reference

| Doc | What's inside |
|---|---|
| [Reference](docs/reference.md) | Every CLI flag, HTTP endpoint, credential import variable, schedule/webhook behavior, package layout, startup recovery, development checks, and the full list of current limits |
| [Examples](examples/README.md) | Runnable scripts and live-harness tips |
| [Two-layer architecture](../../docs/architecture.md) | Core vs Control responsibilities and dependency rules |
| [HarnessDeck Core](../harnessdeck/README.md) | Runtime API, harness setup, and Core concepts |

## Status and limits

**Local alpha MVP (v0.1.0).** Good for local development, demos, and single-team use on localhost. Not ready for production or multi-user deployment yet: no TLS, accounts, roles, distributed workers, cron/timezone schedules, retry backoff, or webhook signature verification; the only auth is a shared bearer token. See the [reference](docs/reference.md#not-yet-included) for the full list.

## License

MIT. See [LICENSE](LICENSE).

<p align="center">
  <sub><a href="../../README.md">← Back to HarnessDeck</a> · <a href="#top">Back to top ↑</a></sub>
</p>
