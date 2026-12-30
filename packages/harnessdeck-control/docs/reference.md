# HarnessDeck Control reference

Detailed reference for [HarnessDeck Control](../README.md): CLI flags, HTTP API, credential import, schedule and webhook behavior, architecture, development checks, and current limits.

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
| `--token` | off | Require one shared `Authorization: Bearer <token>` on `/api/*`; falls back to `HARNESSDECK_CONTROL_TOKEN`. |
| `--token-owner` | off | Repeatable `OWNER=TOKEN`; each token gets its own owner scope for tasks, events, approvals, schedules, and webhooks. Cannot be combined with `--token`. |
| `--opencode-config` | off | Read DeepSeek provider credentials from an OpenCode JSONC config at startup. |
| `--opencode-provider` | first DeepSeek provider | Provider name inside the OpenCode config; requires `--opencode-config`. |
| `--plugin` | off | Repeatable `module:attribute` plugin class or zero-argument factory loaded at startup. |

`hd-control --version` prints the package version.

## HTTP API

All endpoints return JSON except the dashboard assets. When auth is enabled, every `/api/*` route — including `/api/events/stream` and `/api/hooks/{id}` — requires the bearer token.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Dashboard |
| `GET` | `/api/health` | Service health and version |
| `GET` | `/api/harnesses` | Registered harness names |
| `GET` | `/api/tasks` | List tasks (optional `?limit=`) |
| `POST` | `/api/tasks` | Create task: `{"prompt": "...", "harness": "mock", "workspace": ".", "instructions": "", "title": "", "priority": 0, "max_attempts": 1, "skills": [], "mcp_servers": []}`. Optional idempotency via `Idempotency-Key` header or `idempotency_key` body field. |
| `GET` | `/api/tasks/{id}` | Task detail with `events` and `approvals` |
| `POST` | `/api/tasks/{id}/resume` | Resume from checkpoint: `{"prompt": "optional continuation"}` (fails with `continuation_unavailable` if the checkpoint no longer matches the task or is corrupt) |
| `POST` | `/api/tasks/{id}/cancel` | Cancel a queued, running, or waiting-approval task. Optional body: `{"expected_attempt": 1}`; a mismatch returns 409. |
| `GET` | `/api/approvals` | List approvals (optional `?status=pending&task_id=`) |
| `POST` | `/api/approvals/{id}/resolve` | Resolve approval: `{"approved": true, "reason": "..."}`. Fails closed with `continuation_unavailable` if the task attempt, config, or action changed. |
| `GET` | `/api/events` | Events (optional `?task_id=&after_id=&limit=`) |
| `GET` | `/api/events/stream` | Server-Sent Events stream (optional `?task_id=&after_id=`; `Last-Event-ID` is accepted as a cursor) |
| `GET` | `/api/metrics` | Owner-scoped outcome metrics: task status/harness counts, tokens, cost, duration, approvals, deliveries |
| `GET` | `/api/deliveries` | List delivery receipts (optional `?status=&task_id=`) |
| `GET` | `/api/deliveries/{id}` | Read one delivery receipt |
| `POST` | `/api/deliveries/{id}/ack` | Acknowledge delivery: `{"receipt": "..."}`; does not re-run the task |
| `POST` | `/api/deliveries/{id}/fail` | Mark pending delivery failed: `{"reason": "..."}` |
| `POST` | `/api/deliveries/{id}/retry` | Re-queue a failed delivery for another attempt |
| `GET` / `POST` | `/api/schedules` | List or create schedules: `{"name", "prompt", "interval_seconds", "harness", "workspace", "instructions", "enabled"}` |
| `GET` / `DELETE` | `/api/schedules/{id}` | Read or delete one schedule |
| `POST` | `/api/schedules/{id}/run` | Enqueue one task immediately |
| `POST` | `/api/schedules/{id}/pause` · `/resume` | Pause or resume a schedule |
| `GET` / `POST` | `/api/webhooks` | List or create webhook templates (`name`, `prompt`, `harness`, `workspace`, `instructions`, `enabled`) |
| `GET` / `DELETE` | `/api/webhooks/{id}` | Read or delete one webhook |
| `POST` | `/api/webhooks/{id}/pause` · `/resume` | Pause or resume a webhook |
| `POST` | `/api/hooks/{id}` | Trigger a webhook with an optional JSON payload; returns the new task |

Create a task:

```bash
curl -s -X POST http://127.0.0.1:8765/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"prompt": "remember cobalt", "harness": "mock", "workspace": "."}'
```

Follow live events (Server-Sent Events):

```bash
curl -N http://127.0.0.1:8765/api/events/stream
```

### Task input details

- **Skills:** `skills` entries may be paths to `SKILL.md` folders, inline `{name, description, instructions}` mappings, or `Skill` objects.
- **MCP servers:** `mcp_servers` entries are portable `McpServerSpec` mappings (stdio or Streamable HTTP).
- Both are validated at submit, stored with the task, returned by the API, and passed to Core for execution. Mock ignores MCP processes and prompt text.
- **Local-only caution:** skill text and MCP `env`/`headers` are stored in the local SQLite database because they belong to the task. Do not put long-lived secrets there — inherit them from the Control server environment instead.

## Plugins and profiles

Control is embeddable without HTTP/UI: use `ControlService` directly, and add optional capabilities through typed plugins.

```python
from harnessdeck_control import BaseControlPlugin, ControlProfile, ControlService

class AuditPlugin(BaseControlPlugin):
    name = "audit"
    def on_start(self, service):
        service.add_event_listener(self._on_event)
    def on_stop(self, service):
        service.remove_event_listener(self._on_event)
    def _on_event(self, event):
        ...

profile = ControlProfile(name="team", plugins=(AuditPlugin(),))
service = ControlService(".harnessdeck/control.db", profile=profile)
```

- A plugin exposes `name`, `on_start(service)`, and `on_stop(service)`. Plugins start in order on `ControlService.start()` and stop in reverse on `stop()`; if a plugin fails to start, already-started plugins are stopped and the error is raised.
- Plugins can be passed to `ControlService(plugins=[...])`, bundled in `ControlProfile`, passed to `ControlServer(profile=..., plugins=...)`, or loaded from the CLI with repeatable `--plugin module:attribute` (class or zero-argument factory).
- Installed packages can publish entry points in the `harnessdeck_control.plugins` group and be loaded with `load_entry_point_plugins()`.
- The HTTP adapter, SQLite store, dashboard, and scheduler are optional layers around the same service; the core runtime has no HTTP or UI dependency.

## Deliveries and metrics

Task execution is separate from result delivery:

- When a task completes, Control creates a pending `result` delivery receipt in SQLite (attempt and payload included) and emits `delivery.created`.
- Consumers read `/api/deliveries` (or the Python API), then acknowledge with a receipt via `/api/deliveries/{id}/ack`. Acknowledging, failing, or retrying a delivery never re-runs the agent task. Failed deliveries can be retried with `/api/deliveries/{id}/retry`.
- Delivery events are appended to the task audit trail (`delivery.created`, `delivery.delivered`, `delivery.failed`, `delivery.retried`).
- Artifact deliveries are reserved for a future portable artifact model; the record already carries a `kind` field.
- `GET /api/metrics` returns owner-scoped aggregate outcomes: task counts by status and harness, token/cost/duration totals, approval counts by status, and delivery counts by status.

## Durability and safety

- **Idempotency keys.** `ControlService.submit(request, idempotency_key=...)` and `POST /api/tasks` accept an idempotency key (header or body). Repeating the same key with the same request returns the original task without queuing a second one; reusing the key with a different payload returns 409 Conflict.
- **Attempt identity.** Every task event carries its `attempt`; `POST /api/tasks/{id}/cancel` can require an `expected_attempt`, so a stale UI cannot cancel a later retry.
- **Attempt- and action-bound approvals.** Each approval stores its `attempt` and an `action_fingerprint` over the task configuration, prompt, tool name, arguments, and reason. If the task attempt, configuration, or action changed before resolution, the approval expires with `continuation_unavailable` and the pending turn is denied rather than resumed.
- **Checkpoint validation.** Checkpoints store a fingerprint of the task’s harness, workspace, instructions, skills, and MCP servers. Resume rejects a corrupt checkpoint or one saved under a different configuration with `continuation_unavailable`; the stored harness must also match.
- **Unknown tool outcomes.** Tool events include `tool_call_id`. If a task fails, is interrupted, or is recovered after restart while a tool call has started but not completed, Control records `tool.outcome_unknown` and marks the task `tool_outcome_unknown` instead of retrying a possible side effect. Verify the external outcome before resuming.
- **Resumable event streams.** Events are persisted in SQLite with monotonic IDs. SSE clients can reconnect with `?after_id=` or the standard `Last-Event-ID` header; replay pages through the full backlog before switching to live delivery.
- **Owner scoping.** Named bearer tokens (`--token-owner owner=token` or `ControlServer(tokens={...})`) bind each request to an owner. Tasks, events, approvals, checkpoints, schedules, webhooks, idempotency keys, and SSE streams are isolated by owner. The legacy single `--token` and no-token local modes use the `local` owner.

## The dashboard

The dashboard is the included local console and one client of the same HTTP API. It is meant for watching runs, answering approvals, and managing schedules and webhooks; builders drive Control from the HTTP or Python API in their own product.

<p align="center">
  <img src="assets/control-dashboard.png" alt="HarnessDeck Control dashboard with Board and Automations tabs, a task queue with priorities and retries, a live run showing queued, running, tool started, and approval needed events, and a Needs you approval card allowing or denying deploy(staging)." width="100%">
</p>

- **Board tab** — task queue (prompt, harness, workspace, priority, retries, skills/MCP), live run events for the selected task, and pending approvals under **Needs you** with **Allow** / **Deny**.
- **Automations tab** — fixed-interval schedules (**Run now**, **Pause**, **Resume**) and webhook triggers with copy-ready URLs, pause/resume, delete, and manual trigger.
- **Live updates** — the dashboard is a static page served by the same process. It consumes Server-Sent Events from `/api/events/stream` with a slow polling fallback (15 s) and automatic reconnect, so live runs and Automations update as soon as the backend emits an event. When bearer auth is enabled, it asks for the API token on a 401 and stores it in browser `localStorage`.

## Auth boundary

By default the server binds to loopback only and needs no token. Binding to a non-loopback host without a token is refused. With `--token` (or `HARNESSDECK_CONTROL_TOKEN`), all `/api/*` routes require one shared bearer token while static dashboard files stay public. For light multi-user separation, repeat `--token-owner OWNER=TOKEN` (or pass `tokens={owner: token}` to `ControlServer`): each token becomes a separate owner, and tasks, events, approvals, checkpoints, schedules, webhooks, and SSE streams are visible and actionable only within that owner scope. There is still no TLS, account lifecycle, roles, or fine-grained permissions.

## Reuse DeepSeek credentials from OpenCode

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

## Approvals

When an agent wants to run a tool that needs approval, the task pauses, the request is saved in SQLite, and you decide from code (`POST /api/approvals/{id}/resolve`) or from the dashboard. Allow and the turn continues; deny and nothing runs. It works across every harness, including native approval requests.

<p align="center">
  <img src="assets/control-approvals.svg" alt="Approvals in Control: an agent calls a tool, the task pauses with the approval saved, you decide in code or in the dashboard, allow continues the turn, deny means nothing runs." width="100%">
</p>

## Built-in demo tool

For harnesses that advertise portable host tools (Claude, Codex, openJiuwen, mock), Control provides a `deploy(target)` host tool and requests approval for it. For real harnesses it enables `require_tool_approval`. This tool only returns a string; it does not deploy anything. Later versions can replace it with pluggable host tools.

DeepSeek and ACP do not advertise portable host tools; Control still runs tasks on them and routes any native approval requests to the inbox.

## Startup and recovery

On startup, queued tasks resume in the worker pool. Any task that was running or waiting for approval when the previous process stopped is marked failed with `control_interrupted`, and its pending approvals expire. If it has a saved checkpoint, it can be resumed from that checkpoint.

## Package layout

| Module | Responsibility |
|---|---|
| `domain/` | `Task`, `TaskRequest`, `TaskResult`, `TaskStatus`, `ApprovalRecord`, `ApprovalStatus`, `EventRecord`, `Schedule`, `ScheduleRequest`, `Webhook`, `WebhookRequest`, task skills/MCP normalization helpers, errors |
| `executor/` | `TaskExecutor` over Core's public `Runtime` API; turns Core events into callbacks, handles host tools, exports checkpoints |
| `store/` | `SQLiteStore`: tasks, approvals, checkpoints, events, schedules, webhooks, crash recovery |
| `service.py` | `ControlService`: validation, worker pool, scheduler loop, approval bridge, checkpoint/resume, events, usage totals, webhooks |
| `api/` | `ControlServer`: stdlib HTTP server, SSE, static dashboard |
| `events/`, `usage/` | Reserved for dedicated live-stream adapters and cost accounting |
| `web/` | Static dashboard (`index.html`, `app.js`, `style.css`) |

## Boundary

Control depends on **HarnessDeck Core's public top-level API only**. It must not import `harnessdeck.harnesses.*`, adapter internals, or private modules. Core never imports Control. `scripts/check_boundaries.py` and Control CI enforce this; CI builds the Core wheel, installs it, then tests Control against it. See [docs/architecture.md](../../../docs/architecture.md) for the shared rules.

## Not yet included

- TLS, account lifecycle, roles, or fine-grained permissions; auth is either one shared bearer token or named owner tokens with per-owner resource isolation — prefer `127.0.0.1`, and use a tunnel/VPN if you expose it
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

MIT. See [LICENSE](../LICENSE).
