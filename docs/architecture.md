# HarnessDeck architecture: Core and Control

HarnessDeck is split into two layers so the runtime stays small and embeddable
while team workflows can grow independently.

```text
Your app / team UI
   └─ HarnessDeck Control (optional): tasks, queue, approvals UI, schedules, audit
        └─ HarnessDeck Core: Runtime, sessions, events, tools, MCP, skills, checkpoints
             └─ adapters: Claude Code · Codex · DeepSeek · openJiuwen · ACP · mock
```

## HarnessDeck Core

`packages/harnessdeck` — distribution `harnessdeck`, CLI `hd` / `hdeck`.

Core is the runtime library. It owns:

- the shared contract: models, events, errors, enums, protocols
- `Runtime` and `RuntimeSession`, supervision, and adapter registry
- the harness adapters and the conformance/testing kit
- streaming events, host tools, MCP servers, portable skills, approvals, checkpoints

Core knows nothing about task queues, users, schedules, dashboards, billing, or
tenancy. See [Core architecture](../packages/harnessdeck/docs/architecture.md)
and [writing a harness adapter](../packages/harnessdeck/docs/harness-adapters.md).

## HarnessDeck Control

`packages/harnessdeck-control` — distribution `harnessdeck-control`, CLI `hd-control`.

Control is the optional management layer built on Core's public API. It owns:

- task requests, queueing, scheduling, and durable run records
- approval inboxes and team policy UI
- live run views built from normalized Core events
- checkpoint storage and resume across worker restarts
- token, cost, and spend accounting plus an audit log
- HTTP/SSE/WebSocket API and, later, a web UI

Current status: **local alpha MVP** — SQLite task queue with priorities,
automatic retries, per-task portable skills and MCP server declarations, a
configurable worker pool (default 2), task cancellation, approval inbox,
checkpoint save/resume, task/tool/approval events,
fixed-interval schedules and webhook triggers,
token/cost/duration totals, optional shared bearer-token auth, optional runtime
import of DeepSeek provider credentials from an OpenCode JSONC config, stdlib
HTTP API with SSE event streaming, a static browser dashboard
(`hd-control serve`) with Board and Automations tabs, and runnable examples
under `packages/harnessdeck-control/examples/`.
TLS, multi-user accounts/RBAC, distributed workers, cron/timezone schedules,
WebSocket push, and pluggable host tools are not implemented yet. See the
[Control README](../packages/harnessdeck-control/README.md).

## Dependency rule

```text
Control  ──depends on──►  harnessdeck (public top-level API only)
Core     ──depends on──►  nothing from Control
```

- Control must not import `harnessdeck.harnesses.*`, adapter internals, or
  private modules. `scripts/check_boundaries.py` checks this, and CI installs a
  built Core wheel before testing Control against it.
- Core must stay usable without Control. Features belong in Core only when they
  are runtime primitives needed by every host; team workflow features belong in
  Control.
