# HarnessDeck Control

HarnessDeck Control is the optional management layer above [HarnessDeck Core](../harnessdeck/README.md).

Core runs agents. Control is where a team turns that runtime into shared work:

- a shared task queue backed by SQLite
- an approval inbox with pending, approved, denied, and expired states
- checkpoints saved after each turn and resumable later
- live run events and an audit trail
- token and duration totals per task
- a local HTTP API and browser dashboard

## Status

**Local alpha MVP (v0.1.0).** Everything listed below works locally in one
process with one worker. See [Not yet included](#not-yet-included) for what is
still missing before this is a multi-user or production service.

## Install for development

From the repository root, install Core first and then Control:

```bash
python -m pip install -e "packages/harnessdeck"
python -m pip install -e "packages/harnessdeck-control[dev]"
```

## Run the dashboard

```bash
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db
```

Open <http://127.0.0.1:8765>. The default database is
`~/.harnessdeck/control.db`; `--db` overrides it.

On startup, queued tasks resume in the worker; any task that was running or
waiting for approval when the previous process stopped is marked failed with
`control_interrupted`, and its pending approvals are expired. You can resume it
again from its saved checkpoint if one exists.

## What works

- **Task queue:** create tasks with a prompt, harness (`mock`, `claude`,
  `codex`, `deepseek`, `openjiuwen`, `acp`), workspace, optional instructions,
  and title. A single background worker runs queued tasks in order.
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
- **Usage totals:** token totals and duration accumulate on each task from the
  harness `TurnResult`.
- **HTTP API:** documented below; the dashboard is a static page served by the
  same process and polls the API.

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
| `POST` | `/api/tasks` | Create task: `{"prompt": "...", "harness": "mock", "workspace": ".", "instructions": "", "title": ""}` |
| `GET` | `/api/tasks/{id}` | Task detail with `events` and `approvals` |
| `POST` | `/api/tasks/{id}/resume` | Resume from checkpoint: `{"prompt": "optional continuation"}` |
| `GET` | `/api/approvals` | List approvals (optional `?status=pending&task_id=`) |
| `POST` | `/api/approvals/{id}/resolve` | Resolve approval: `{"approved": true, "reason": "..."}` |
| `GET` | `/api/events` | Events (optional `?task_id=&after_id=&limit=`) |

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
    service = ControlService(".harnessdeck/control.db")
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

## Package layout

| Module | Responsibility |
|---|---|
| `domain/` | `Task`, `TaskRequest`, `TaskResult`, `TaskStatus`, `ApprovalRecord`, `ApprovalStatus`, `EventRecord`, errors |
| `executor/` | `TaskExecutor` over Core's public `Runtime` API; turns tool events into callbacks, exports checkpoints |
| `store/` | `SQLiteStore`: tasks, approvals, checkpoints, events schema + crash recovery |
| `service.py` | `ControlService`: validation, queue worker, approval bridge, checkpoint/resume, events, usage totals |
| `api/` | `ControlServer`: stdlib HTTP server + static dashboard |
| `events/`, `usage/` | Reserved for dedicated live-stream adapters and cost accounting |
| `web/` | Static dashboard (`index.html`, `app.js`, `style.css`) |

## Boundary

Control depends on **HarnessDeck Core's public API only**. It must not import
`harnessdeck.harnesses.*`, adapter internals, or private modules.
`scripts/check_boundaries.py` and Control CI enforce this; CI builds the Core
wheel, installs it, then tests Control against it.

## Not yet included

- HTTP authentication, TLS, multi-user accounts, or RBAC — **bind to
  localhost only**; do not expose this server to a network yet
- Multiple workers, priority queues, retries, schedules, or webhooks
- SSE/WebSocket push (the dashboard polls every 1.5 s)
- Pluggable host tools, per-task MCP servers, skills, or model configuration
- Cost/currency accounting (tokens and duration only)
- Screenshot/timeline UI for large event histories

## Tests

```bash
python -m pytest -p no:logging -q
```

## License

MIT. See [LICENSE](LICENSE).
