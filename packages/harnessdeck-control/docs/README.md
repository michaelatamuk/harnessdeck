# HarnessDeck Control docs

Control is the management layer above [HarnessDeck Core](../../harnessdeck/README.md).

Implemented in the local alpha MVP:

- SQLite-backed task queue with priorities, automatic retries, a configurable
  worker pool (default 2), cancellation (including approval expiry), and
  per-task portable skills + MCP server declarations
- approval inbox persisted in SQLite and exposed through the dashboard/HTTP API
- checkpoint save and resume for completed, failed, or cancelled tasks
- task/tool/approval/checkpoint events for live runs and audit, pushed to the
  dashboard over Server-Sent Events (`/api/events/stream`)
- fixed-interval schedules and webhook triggers (`/api/hooks/{id}`)
- token, harness-reported cost, and duration totals per task
- optional shared bearer-token auth and OpenCode DeepSeek provider import
- local HTTP API and static browser dashboard (`hd-control serve`) with
  **Board** and **Automations** tabs for schedules and webhooks
- runnable examples in [`../examples/`](../examples/README.md)

The [Control README](../README.md) has installation, dashboard, API, mock-task
recipes, examples, module layout, and the list of features not yet included.
For the shared two-layer overview, see the repository's
[architecture doc](../../../docs/architecture.md).
