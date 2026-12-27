<a id="top"></a>

<p align="center">
  <img src="../harnessdeck/docs/assets/logo.svg" width="72" height="72" alt="HarnessDeck logo">
</p>

<h1 align="center">HarnessDeck Control</h1>

<p align="center">
  <strong>Your team's control room for agent work — built on HarnessDeck Core.</strong>
</p>

<p align="center">
  Queue tasks across Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock. Handle approvals, save and resume checkpoints, and run schedules and webhooks — from the dashboard, HTTP API, or Python API.
</p>

<p align="center">
  <a href="#three-ways-to-use-control">Three ways in</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#the-dashboard">Dashboard</a> ·
  <a href="#what-you-get">Features</a> ·
  <a href="#automations">Automations</a> ·
  <a href="#http-api">API</a> ·
  <a href="#examples">Examples</a> ·
  <a href="#not-yet-included">Limits</a>
</p>

<p align="center">
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml/badge.svg?branch=main" alt="Control CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" alt="License: MIT"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#not-yet-included"><img src="https://img.shields.io/badge/status-local_alpha-F59E0B?style=flat-square" alt="Status: local alpha"></a>
</p>

HarnessDeck Control is the optional management layer above [HarnessDeck Core](../harnessdeck/README.md). Core runs agents through one Runtime API. Control turns that runtime into shared work: a durable task queue backed by SQLite, a worker pool, an approval inbox, checkpoints, live events, schedules, and webhooks — usable from a local dashboard, an HTTP API, or a Python API.

> [!NOTE]
> **Local alpha MVP (v0.1.0).** Everything on this page runs locally in one process against one SQLite file, with a configurable worker pool (default 2). It has no TLS, user accounts, or roles yet — keep it bound to localhost. See [Not yet included](#not-yet-included).

## Three ways to use Control

The dashboard is the human operator view built on top of the same HTTP API. The HTTP and Python APIs are the integration surface for everything programmatic: batch submissions, policy-driven approvals, custom UIs, and wiring Control into other tools.

| Way in | Best for | Entry point |
|---|---|---|
| **Dashboard** | Human operator work: queue quick tasks, watch live runs, allow/deny approvals, manage schedules and webhooks | `http://127.0.0.1:8765` after `hd-control serve` |
| **HTTP API** | Integration from any language or tool: submit tasks, stream events over SSE, resolve approvals, manage schedules and webhooks | `/api/*` JSON + SSE |
| **Python API** | Embedding the same queue, workers, approvals, and checkpoints inside your own Python app or service | `ControlService`, `ControlServer` |

Every dashboard action goes through `/api/*`, so anything the dashboard can do, code can do too. For larger workflows — bulk jobs, approvals decided by your own policy, custom dashboards, or ticket and CI triggers — use the HTTP or Python API.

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

### Run the dashboard

```bash
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db --workers 2
```

Open <http://127.0.0.1:8765>. The default database is `~/.harnessdeck/control.db`; `--db` overrides it. `--workers` accepts 1–32 (default 2).

### Call the HTTP API

With the server running, submit a task and follow live events:

```bash
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "remember cobalt", "harness": "mock", "workspace": "."}'

# optional: follow live events (Server-Sent Events)
curl -N http://127.0.0.1:8765/api/events/stream
```

### Embed the Python API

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

Use `ControlServer` instead when you want to start the HTTP API and dashboard programmatically from Python.

### Try it without credentials

Pick the `mock` harness in the task form, or use the API:

| Goal | Prompt | What you should see |
|---|---|---|
| Plain turn | `hello control` | `Echo: hello control` |
| Save checkpoint, then resume | `remember cobalt`, then **Resume** with `recall` | `Stored: cobalt`, then `Memory: cobalt` |
| Approval — allow | `tool:deploy {"approval": true, "target": "staging"}` | Appears under **Needs you**; **Allow** runs the tool and the turn finishes |
| Approval — deny | `tool:deploy {"approval": true, "target": "production"}` | **Deny** returns a denied tool result; nothing runs |

`mock` is a deterministic test harness with no credentials. Real work runs on the Core adapters:

- Install/configure a harness exactly as [HarnessDeck Core](../harnessdeck/README.md) expects. Control never stores harness credentials.
- The built-in `deploy(target)` tool is only a demo — it requests approval and returns a string; it deploys nothing. It is offered to harnesses that support host tools (Claude, Codex, openJiuwen, mock), where Control enables `require_tool_approval`.
- DeepSeek and ACP do not expose portable host tools. Control still runs tasks on them and routes any native approval requests to the inbox.

## The dashboard

The operator view — and one client of the same HTTP API. Use it to watch work, unblock approvals, and manage automations; use the API when you need to drive Control from code or another tool.

<p align="center">
  <img src="docs/assets/control-dashboard.png" alt="HarnessDeck Control dashboard with Board and Automations tabs, a task queue with priorities and retries, a live run showing queued, running, tool started, and approval needed events, and a Needs you approval card allowing or denying deploy(staging)." width="100%">
</p>

**Board tab**

- **Task queue** — create a task with a prompt, harness, workspace, optional instructions, priority, max attempts, and optional per-task skills/MCP. The harness picker is ordered **Claude → Codex → DeepSeek → openJiuwen → ACP → mock**.
- **Live run** — ordered events for the selected task: queued, started, tool calls, approvals, checkpoint saved, completed/failed. Updates arrive over Server-Sent Events as the backend emits them.
- **Needs you** — pending approvals with **Allow** / **Deny**. The task resumes or fails closed as soon as you decide.

**Automations tab**

- Fixed-interval schedules with **Run now**, **Pause**, and **Resume**.
- Webhook triggers with copy-ready hook URLs, pause/resume, delete, and a manual trigger button.

The dashboard is a static page served by the same process. It opens an SSE connection to `/api/events/stream`, reconnects automatically, and falls back to 15-second polling if the stream is unavailable. When bearer auth is enabled, the dashboard asks for the API token on a 401 and keeps it in browser `localStorage`.

## How Control fits

<p align="center">
  <img src="docs/assets/control-overview.svg" alt="HarnessDeck Control sits above HarnessDeck Core. Control is usable from a dashboard, HTTP API, or Python API and provides a task queue, workers, approvals, checkpoints, automations, and live events in one SQLite file; Core provides one Runtime API over Claude Code, Codex, DeepSeek, openJiuwen, ACP, and mock." width="100%">
</p>

| Layer | What it owns |
|---|---|
| **[HarnessDeck Core](../harnessdeck/README.md)** | Runtime API, sessions, normalized events, host tools, MCP, portable skills, approvals, checkpoints, harness adapters |
| **HarnessDeck Control** | Task queue and worker pool, approval inbox, durable SQLite records, checkpoint/resume, live events and audit, schedules and webhooks, usage totals, bearer auth, OpenCode credential import, dashboard, HTTP API, and Python API |

Control imports **HarnessDeck Core's public top-level API only**. It never imports adapter internals or private modules, and Core never imports Control. `scripts/check_boundaries.py` and Control CI enforce this; CI builds the Core wheel, installs it, then tests Control against it. See [docs/architecture.md](../../docs/architecture.md) for the boundary rules.

## What you get

| Feature | What it does |
|---|---|
| **Task queue & workers** | Tasks are stored in SQLite and claimed atomically by a pool of 1–32 workers (default 2) in priority order, then oldest first. Multiple tasks can run or wait for approval at once. |
| **Priority & retries** | `priority` runs from `-1000` to `1000` (higher first; the UI offers high/normal/low). `max_attempts` runs from 1 to 10 (default 1). A failed attempt with attempts left is re-queued with a `task.retrying` event; there is no retry delay yet. |
| **Cancellation** | Cancel a queued, running, or waiting-approval task from the dashboard or API. Pending approvals expire and the worker moves on. |
| **Approvals** | Every approval request is saved as pending (approved, denied, or expired). Allow or deny from the dashboard or API; nothing runs until allowed, and a deny fails closed. |
| **Checkpoints & resume** | After a successful turn, Control exports the session checkpoint and saves it with the task. A finished task with a checkpoint can be queued again with `resume`, optionally with a new continuation prompt. |
| **Live events & audit** | Task, tool, approval, and checkpoint events are persisted in SQLite and shown live in the dashboard. The same history is available from `/api/events`. |
| **Per-task skills & MCP** | Attach portable skills (paths to `SKILL.md` folders or inline `{name, description, instructions}` objects) and portable MCP server declarations (stdio or Streamable HTTP) to a single task. They are validated at submit, stored with the task, and passed to Core. |
| **Usage totals** | Prompt/completion tokens, harness-reported cost (`cost_micros` / `currency`), and duration accumulate per task. Cost stays zero when a harness does not report it. |
| **Shared-token auth (optional)** | `--token` or `HARNESSDECK_CONTROL_TOKEN` requires `Authorization: Bearer <token>` on every `/api/*` request, including SSE and webhook triggers. |
| **OpenCode credential import (optional)** | Read one DeepSeek provider from an OpenCode JSONC config at startup and configure openJiuwen and DeepSeek through process environment variables. Nothing is printed, logged, or stored in SQLite. |

> [!IMPORTANT]
> **Local-only caution for skills and MCP:** skill text and MCP `env`/`headers` are stored in the local SQLite database because they belong to the task. Do not put long-lived secrets there — inherit them from the Control server environment instead.

## Automations

### Schedules

Create a fixed-interval schedule (`interval_seconds` > 0). The first run happens after one interval; a 0.5-second scheduler tick enqueues a new task for each due schedule and records `last_run_at`, `last_task_id`, and `next_run_at`. **Pause** / **Resume** shift the next run; **Run now** enqueues immediately even while paused. Schedules auto-pause if their harness or workspace disappears.

```bash
curl -s -X POST http://127.0.0.1:8765/api/schedules \
  -H "Content-Type: application/json" \
  -d '{"name": "Hourly check", "prompt": "hello from schedule", "interval_seconds": 3600, "harness": "mock", "workspace": "."}'
```

### Webhooks

Create a webhook template and Control gives it an unguessable hook id. `POST /api/hooks/{id}` enqueues a task; an optional JSON payload is appended to the prompt under `Trigger payload:`. Webhooks can be paused, resumed, deleted, and triggered manually from the **Automations** tab.

```bash
curl -s -X POST http://127.0.0.1:8765/api/hooks/<hook-id> \
  -H "Content-Type: application/json" \
  -d '{"ticket": "SUP-42", "priority": "high"}'
```

When bearer auth is enabled, `/api/hooks/{id}` also requires the token.

## Credentials

### Reuse DeepSeek credentials from OpenCode (optional)

If you already have DeepSeek providers in an OpenCode JSONC config, Control can read one provider's API key, base URL, and model at startup and configure both `openjiuwen` and `deepseek` for that server process:

```bash
hd-control serve --opencode-config "C:\Users\you\Documents\opencode.jsonc"
# Optional when several DeepSeek providers exist:
hd-control serve --opencode-config "...\opencode.jsonc" --opencode-provider deepseek-site-toga
```

- The provider is selected explicitly, or as the first provider whose name, base URL, or models mention `deepseek`.
- The preferred model is the first with `flash` in its name, otherwise the first listed model.
- Sets `OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`, `OPENJIUWEN_API_BASE`, `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL` (using `/anthropic` for `api.deepseek.com`), and a default `DSH_HOME` if unset.
- Values are read into the server process environment only. They are **not printed, logged, stored in SQLite, or written to repository files**. Existing environment variables win over the file.

### Auth boundary

By default the server binds to loopback only and needs no token. Binding to a non-loopback host without a token is refused. With `--token` (or `HARNESSDECK_CONTROL_TOKEN`), all `/api/*` routes require a bearer token while static dashboard files stay public. This is a single shared token — no TLS, users, roles, or per-user permissions yet.

## CLI reference

```bash
hd-control serve [--host HOST] [--port PORT] [--db DB] [--workers WORKERS]
                 [--token TOKEN] [--opencode-config PATH]
                 [--opencode-provider NAME]
```

| Flag | Default | Purpose |
|---|---|---|
| `--host` | `127.0.0.1` | Bind address. Non-loopback requires `--token` / `HARNESSDECK_CONTROL_TOKEN`. |
| `--port` | `8765` | Bind port. |
| `--db` | `~/.harnessdeck/control.db` | SQLite database path. |
| `--workers` | `2` | Concurrent task workers (1–32). |
| `--token` | off | Require `Authorization: Bearer <token>` on `/api/*`; falls back to `HARNESSDECK_CONTROL_TOKEN`. |
| `--opencode-config` | off | Read DeepSeek provider credentials from an OpenCode JSONC config at startup. |
| `--opencode-provider` | first DeepSeek provider | Provider name inside the OpenCode config; requires `--opencode-config`. |

`hd-control --version` prints the package version.

## HTTP API

All endpoints return JSON except the dashboard assets. When auth is enabled, every `/api/*` route — including `/api/events/stream` and `/api/hooks/{id}` — requires the bearer token.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Dashboard |
| `GET` | `/api/health` | Service health and version |
| `GET` | `/api/harnesses` | Registered harness names |
| `GET` | `/api/tasks` | List tasks (optional `?limit=`) |
| `POST` | `/api/tasks` | Create task: `{"prompt": "...", "harness": "mock", "workspace": ".", "instructions": "", "title": "", "priority": 0, "max_attempts": 1, "skills": [], "mcp_servers": []}` |
| `GET` | `/api/tasks/{id}` | Task detail with `events` and `approvals` |
| `POST` | `/api/tasks/{id}/resume` | Resume from checkpoint: `{"prompt": "optional continuation"}` |
| `POST` | `/api/tasks/{id}/cancel` | Cancel a queued, running, or waiting-approval task |
| `GET` | `/api/approvals` | List approvals (optional `?status=pending&task_id=`) |
| `POST` | `/api/approvals/{id}/resolve` | Resolve approval: `{"approved": true, "reason": "..."}` |
| `GET` | `/api/events` | Events (optional `?task_id=&after_id=&limit=`) |
| `GET` | `/api/events/stream` | Server-Sent Events stream (optional `?task_id=&after_id=`) |
| `GET` / `POST` | `/api/schedules` | List or create schedules: `{"name", "prompt", "interval_seconds", "harness", "workspace", "instructions", "enabled"}` |
| `GET` / `DELETE` | `/api/schedules/{id}` | Read or delete one schedule |
| `POST` | `/api/schedules/{id}/run` | Enqueue one task immediately |
| `POST` | `/api/schedules/{id}/pause` · `/resume` | Pause or resume a schedule |
| `GET` / `POST` | `/api/webhooks` | List or create webhook templates (`name`, `prompt`, `harness`, `workspace`, `instructions`, `enabled`) |
| `GET` / `DELETE` | `/api/webhooks/{id}` | Read or delete one webhook |
| `POST` | `/api/webhooks/{id}/pause` · `/resume` | Pause or resume a webhook |
| `POST` | `/api/hooks/{id}` | Trigger a webhook with an optional JSON payload; returns the new task |

```bash
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "remember cobalt", "harness": "mock", "workspace": "."}'
```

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

## Architecture

| Module | Responsibility |
|---|---|
| `domain/` | `Task`, `TaskRequest`, `TaskResult`, `TaskStatus`, `ApprovalRecord`, `ApprovalStatus`, `EventRecord`, `Schedule`, `Webhook`, skills/MCP normalization helpers, errors |
| `executor/` | `TaskExecutor` over Core's public `Runtime` API; turns Core events into callbacks, handles host tools, exports checkpoints |
| `store/` | `SQLiteStore`: tasks, approvals, checkpoints, events, schedules, webhooks, crash recovery |
| `service.py` | `ControlService`: validation, worker pool, scheduler loop, approval bridge, checkpoint/resume, events, usage totals, webhooks |
| `api/` | `ControlServer`: stdlib HTTP server, SSE, static dashboard |
| `web/` | Static dashboard (`index.html`, `app.js`, `style.css`) |
| `events/`, `usage/` | Reserved for dedicated live-stream adapters and cost accounting |

**Startup and recovery.** On startup, queued tasks resume in the worker pool. Any task that was running or waiting for approval when the previous process stopped is marked failed with `control_interrupted`, and its pending approvals expire. If it has a saved checkpoint, it can be resumed from that checkpoint.

## Not yet included

- TLS, multi-user accounts, roles, or per-user permissions; the shared bearer token is the only auth option — prefer `127.0.0.1`, and use a tunnel/VPN if you expose it
- Distributed or multi-host workers, retry backoff/delays, or dead-letter queues
- Cron expressions, timezone-aware schedules, or catch-up runs for missed schedules
- Webhook signature verification, rate limits, or auth independent of the server bearer token
- WebSocket push or multi-client fan-out tuning (SSE with keepalives and automatic browser reconnect is implemented; the dashboard also polls every 15 s as a fallback)
- Pluggable host tools or per-task model/adapter configuration (per-task skills and portable MCP servers are supported)
- Cost pricing tables or multi-currency aggregation (only harness-reported `cost_micros` / `currency` is stored)
- Credential management in the UI (only the optional OpenCode DeepSeek import and normal harness environment/config fallbacks exist)
- Screenshot/timeline UI for large event histories

## Development

```bash
# From packages/harnessdeck-control
python -m pytest -p no:logging -q
ruff check src tests examples
mypy --strict src/harnessdeck_control

# From the repository root
python scripts/check_boundaries.py
```

## License

MIT. See [LICENSE](LICENSE).

<p align="center">
  <sub><a href="../../README.md">← Back to HarnessDeck</a> · <a href="#top">Back to top ↑</a></sub>
</p>
