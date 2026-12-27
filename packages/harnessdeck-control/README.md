# HarnessDeck Control

HarnessDeck Control is the optional management layer above [HarnessDeck Core](../harnessdeck/README.md).

Core runs agents. Control is where a team turns that runtime into shared work:

- a shared task queue backed by SQLite, with priorities, retries, cancellation, per-task skills/MCP servers, and a worker pool
- an approval inbox with pending, approved, denied, and expired states
- checkpoints saved after each turn and resumable later
- live run events and an audit trail
- token, harness-reported cost, and duration totals per task
- fixed-interval schedules and webhook triggers
- optional bearer-token API auth and a local HTTP API + browser dashboard

## Status

**Local alpha MVP (v0.1.0).** Everything listed below works locally in one
process with a configurable worker pool (default 2, `--workers`). See
[Not yet included](#not-yet-included) for what is still missing before this is
a multi-user or production service.

## Install for development

From the repository root, install Core first and then Control:

```bash
python -m pip install -e "packages/harnessdeck"
python -m pip install -e "packages/harnessdeck-control[dev]"
```

## Run the dashboard

```bash
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db --workers 2
```

Open <http://127.0.0.1:8765>. The default database is
`~/.harnessdeck/control.db`; `--db` overrides it. `--workers` sets the number
of concurrent task workers (1–32, default 2).

By default the server binds to loopback only and needs no token. To require a
bearer token on every `/api/*` request:

```bash
hd-control serve --host 127.0.0.1 --port 8765 --token "choose-a-long-random-token"
# or set HARNESSDECK_CONTROL_TOKEN in the environment
```

The dashboard shows an API-token field when a request returns 401 and stores
the token in browser `localStorage`. Binding to a non-loopback host without a
token is refused. This is single shared-token auth only — no TLS, users, or
RBAC yet.

### Reuse DeepSeek credentials from OpenCode

If you already have DeepSeek providers in an OpenCode JSONC config, Control can
read one provider's API key, base URL, and model at startup and configure both
`openjiuwen` and `deepseek` for that server process:

```bash
hd-control serve --opencode-config "C:\Users\you\Documents\opencode.jsonc"
# Optional when several DeepSeek providers exist:
hd-control serve --opencode-config "...\opencode.jsonc" --opencode-provider deepseek-site-toga
```

- The provider is selected explicitly or as the first provider whose name,
  base URL, or models mention `deepseek`.
- The preferred model is the first with `flash` in its name, otherwise the
  first listed model.
- Sets `OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`, `OPENJIUWEN_API_BASE`,
  `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL` (using `/anthropic` for
  `api.deepseek.com`), and a default `DSH_HOME` if unset.
- Values are read into the server process environment only. They are not
  printed, logged, stored in SQLite, or written to repo files. Existing
  environment variables win over the file.

On startup, queued tasks resume in the worker; any task that was running or
waiting for approval when the previous process stopped is marked failed with
`control_interrupted`, and its pending approvals are expired. You can resume it
again from its saved checkpoint if one exists.

## What works

- **Task queue:** create tasks with a prompt, harness (picker ordered
  `claude → codex → deepseek → openjiuwen → acp → mock`), workspace, optional
  instructions, title, `priority` (`-1000..1000`, higher runs first; UI offers
  high/normal/low), and `max_attempts` (`1..10`, default 1). A configurable
  worker pool claims queued tasks atomically in priority order (then oldest
  first), so multiple approval-waiting or running tasks can be active at once.
- **Per-task skills and MCP servers:** a task may carry `skills` (paths to
  `SKILL.md` folders, inline `{name, description, instructions}` mappings, or
  `Skill` objects) and `mcp_servers` (portable `McpServerSpec` mappings:
  stdio or Streamable HTTP). They are validated at submit, stored with the
  task, returned by the API, and passed to Core for execution. This works on
  every adapter supported by Core's portable skills/MCP; mock ignores MCP
  processes and prompt text. **Local-only caution:** MCP `env`/`headers` and
  skill text are stored in the local SQLite DB; do not put long-lived secrets
  there — inherit them from the Control server environment instead.
- **Retries:** when an attempt fails with an exception or a non-completed turn
  and attempts remain, the task is re-queued with `attempt + 1` and a
  `task.retrying` event (no backoff/delay yet); after the last attempt it fails
  with attempt/max_attempts in the event data.
- **Approvals:** when a harness asks for approval, Control saves a pending
  approval and waits. Allow or deny it from the dashboard or API; the agent turn
  continues or fails closed. Pending approvals are stored in SQLite.
- **Built-in demo tool:** for harnesses that advertise portable host tools
  (Claude, Codex, openJiuwen, mock), Control provides a `deploy(target)` host
  tool and requests approval for it. For real harnesses it enables
  `require_tool_approval`. This tool only returns a string; it does not deploy
  anything. Later versions can replace it with pluggable host tools.
- **Checkpoints and resume:** after a successful turn, Control exports the
  session checkpoint and saves it with the task. A completed or failed task with
  a saved checkpoint can be resumed, optionally with a new continuation prompt.
- **Live events and audit:** task queued/started/completed/failed events, tool
  started/completed/failed events, approvals requested/resolved, and checkpoint
  saves are persisted and shown in the dashboard.
- **Cancellation:** cancel a queued, running, or waiting-approval task from the
  dashboard or API. Pending approvals for the cancelled task expire, and the
  worker continues with the next queued task.
- **Schedules:** create a fixed-interval schedule (`interval_seconds` > 0;
  first run after one interval). Pause/resume changes the next run; **Run now**
  enqueues immediately even while paused. The scheduler tick (0.5 s) enqueues a
  new task for each due schedule and records `last_run_at`, `last_task_id`, and
  `next_run_at`. Schedules auto-pause if their harness or workspace disappears.
- **Webhooks:** create a webhook template with an unguessable hook id; `POST
  /api/hooks/{id}` enqueues a task and appends the optional JSON payload under
  `Trigger payload:`. Webhooks can be paused, resumed, deleted, and triggered
  from the dashboard's **Automations** tab.
- **Usage totals:** token totals, harness-reported cost (`cost_micros` /
  `currency`), and duration accumulate on each task from the harness
  `TurnResult`. Cost is zero when a harness does not report it.
- **Optional bearer auth:** `--token` / `HARNESSDECK_CONTROL_TOKEN` protects all
  `/api/*` routes (including `/api/hooks/{id}`); static dashboard files remain
  public.
- **Optional OpenCode credential import:** `--opencode-config` reads one
  DeepSeek provider at startup and configures openJiuwen and DeepSeek adapters
  through environment variables; no credentials are written or printed.
- **HTTP API:** documented below; the dashboard is a static page served by the
  same process. It consumes Server-Sent Events from `/api/events/stream` with a
  slow polling fallback (15 s) and automatic reconnect, so live runs and
  Automations update as soon as the backend emits an event.

### Mock examples

The `mock` harness needs no credentials and is useful for trying Control:

| Goal | Prompt | Notes |
|---|---|---|
| Plain turn | `hello control` | Returns `Echo: hello control` |
| Save checkpoint, then resume | `remember cobalt`, then click **Resume** with `recall` | Returns `Stored: cobalt`, then `Memory: cobalt` |
| Approval allow | `tool:deploy {"approval": true, "target": "staging"}` | Appears under **Needs you**; Allow runs the tool |
| Approval deny | `tool:deploy {"approval": true, "target": "production"}` | Deny returns a denied tool result |

For real harnesses, configure them through their normal Core env/config
(credentials are never stored by Control), and note that the built-in `deploy`
tool is only a demo. DeepSeek and ACP do not advertise portable host tools;
Control still runs tasks on them and routes any native approval requests to the
inbox.

## HTTP API

All endpoints return JSON except the dashboard assets.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Dashboard |
| `GET` | `/api/health` | Service health and version |
| `GET` | `/api/harnesses` | Registered harness names |
| `GET` | `/api/tasks` | List tasks (optional `?limit=`) |
| `POST` | `/api/tasks` | Create task: `{"prompt": "...", "harness": "mock", "workspace": ".", "instructions": "", "title": "", "priority": 0, "max_attempts": 1, "skills": [], "mcp_servers": []}`; `skills` entries may be paths or `{name, description, instructions}` |
| `GET` | `/api/tasks/{id}` | Task detail with `events` and `approvals` |
| `POST` | `/api/tasks/{id}/resume` | Resume from checkpoint: `{"prompt": "optional continuation"}` |
| `POST` | `/api/tasks/{id}/cancel` | Cancel a queued, running, or waiting-approval task |
| `GET` | `/api/approvals` | List approvals (optional `?status=pending&task_id=`) |
| `POST` | `/api/approvals/{id}/resolve` | Resolve approval: `{"approved": true, "reason": "..."}` |
| `GET` | `/api/events` | Events (optional `?task_id=&after_id=&limit=`) |
| `GET` | `/api/events/stream` | Server-Sent Events stream of new events (optional `?task_id=&after_id=`); requires the bearer token when set |
| `GET` / `POST` | `/api/schedules` | List or create schedules: `{"name": "...", "prompt": "...", "interval_seconds": 60, "harness": "mock", "workspace": ".", "instructions": "", "enabled": true}` |
| `GET` / `DELETE` | `/api/schedules/{id}` | Read or delete one schedule |
| `POST` | `/api/schedules/{id}/run` | Enqueue one task immediately |
| `POST` | `/api/schedules/{id}/pause` · `/resume` | Pause or resume a schedule |
| `GET` / `POST` | `/api/webhooks` | List or create webhook templates (`name`, `prompt`, `harness`, `workspace`, `instructions`, `enabled`) |
| `GET` / `DELETE` | `/api/webhooks/{id}` | Read or delete one webhook |
| `POST` | `/api/webhooks/{id}/pause` · `/resume` | Pause or resume a webhook |
| `POST` | `/api/hooks/{id}` | Trigger a webhook with an optional JSON payload; returns the new task |

Example:

```bash
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "remember cobalt", "harness": "mock", "workspace": "."}'
```

## Python API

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

## Examples

Runnable scripts live in [`examples/`](examples/README.md):

- `quickstart.py` — submit a task, wait, print events
- `checkpoint_resume.py` — save a checkpoint, resume with a new prompt
- `approvals.py` — two concurrent approval-gated tasks, allow staging / deny production
- `automations.py` — create a schedule and a webhook, trigger both, print their tasks
- `skills_mcp.py` — submit a task with an inline skill and a portable MCP server
- `dashboard_demo.py` — seed demo tasks and serve the dashboard
- `http_client.py` — submit and poll a task over HTTP (with optional bearer token)

## Package layout

| Module | Responsibility |
|---|---|
| `domain/` | `Task`, `TaskRequest`, `TaskResult`, `TaskStatus`, `ApprovalRecord`, `ApprovalStatus`, `EventRecord`, `Schedule`, `ScheduleRequest`, `Webhook`, `WebhookRequest`, task skills/MCP normalization helpers, errors |
| `executor/` | `TaskExecutor` over Core's public `Runtime` API; turns tool events into callbacks, exports checkpoints |
| `store/` | `SQLiteStore`: tasks, approvals, checkpoints, events, schedules, webhooks + crash recovery |
| `service.py` | `ControlService`: validation, worker pool, scheduler loop, approval bridge, checkpoint/resume, events, usage totals, webhooks |
| `api/` | `ControlServer`: stdlib HTTP server + static dashboard |
| `events/`, `usage/` | Reserved for dedicated live-stream adapters and cost accounting |
| `web/` | Static dashboard (`index.html`, `app.js`, `style.css`) |

## Boundary

Control depends on **HarnessDeck Core's public API only**. It must not import
`harnessdeck.harnesses.*`, adapter internals, or private modules.
`scripts/check_boundaries.py` and Control CI enforce this; CI builds the Core
wheel, installs it, then tests Control against it.

## Not yet included

- TLS, multi-user accounts, roles, or per-user permissions; the shared bearer
  token is the only auth option — prefer `127.0.0.1`, and use a tunnel/VPN if
  you expose it
- Distributed or multi-host workers, retry backoff/delays, or dead-letter queues
- Cron expressions, timezone-aware schedules, or catch-up runs for missed schedules
- Webhook signature verification, rate limits, or auth independent of the server bearer token
- WebSocket push or multi-client fan-out tuning (SSE with keepalives and automatic
  browser reconnect is implemented; the dashboard also polls every 15 s as a fallback)
- Pluggable host tools or per-task model/adapter configuration (per-task skills and portable MCP servers are supported)
- Cost pricing tables or multi-currency aggregation (only harness-reported
  `cost_micros`/`currency` is stored)
- Credential management in the UI (only the optional OpenCode DeepSeek import
  and normal harness environment/config fallbacks exist)
- Screenshot/timeline UI for large event histories

## Tests

```bash
python -m pytest -p no:logging -q
```

## License

MIT. See [LICENSE](LICENSE).
