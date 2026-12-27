# HarnessDeck Control docs

Control is the management layer above [HarnessDeck Core](../../harnessdeck/README.md).

Implemented in the local alpha MVP:

- SQLite-backed task queue with a single background worker
- approval inbox persisted in SQLite and exposed through the dashboard/HTTP API
- checkpoint save and resume for completed or failed tasks
- task/tool/approval/checkpoint events for live runs and audit
- token and duration totals per task
- local HTTP API and static browser dashboard (`hd-control serve`)

The [Control README](../README.md) has installation, dashboard, API, mock-task
recipes, module layout, and the list of features not yet included. For the shared
two-layer overview, see the repository's [architecture doc](../../../docs/architecture.md).
