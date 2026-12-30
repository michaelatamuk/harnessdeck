# HarnessDeck Control examples

Run these from `packages/harnessdeck-control` with the project virtual
environment active. Mock examples need no model credentials.

| Script | What it shows |
|---|---|
| [`quickstart.py`](quickstart.py) | Submit one task through `ControlService`, wait for completion, and print its events. |
| [`checkpoint_resume.py`](checkpoint_resume.py) | Save a checkpoint after `remember cobalt`, then resume the same task with `recall`. |
| [`approvals.py`](approvals.py) | Run two approval-gated tasks concurrently; allow staging and deny production by host policy. |
| [`automations.py`](automations.py) | Create a schedule and a webhook, trigger both, and print their tasks. |
| [`skills_mcp.py`](skills_mcp.py) | Submit a task with an inline skill and a portable MCP server declaration. |
| [`durability.py`](durability.py) | Idempotent submit, acknowledge a result delivery receipt, print outcome metrics. |
| [`owner_scoping.py`](owner_scoping.py) | Two named tokens see only their own tasks through the HTTP API. |
| [`dashboard_demo.py`](dashboard_demo.py) | Seed a demo database and serve the dashboard at `http://127.0.0.1:8787`. |
| [`http_client.py`](http_client.py) | Submit and poll a task against a running server over HTTP (supports `--token`). |

```bash
python examples/quickstart.py
python examples/checkpoint_resume.py
python examples/approvals.py
python examples/automations.py
python examples/skills_mcp.py
python examples/durability.py
python examples/owner_scoping.py
python examples/dashboard_demo.py --reset
# in another terminal:
python examples/http_client.py --url http://127.0.0.1:8787
```

Each script accepts `--db PATH`; defaults live under `.harnessdeck/` (gitignored).

## Live harnesses

The examples use the deterministic `mock` harness. To run real openJiuwen or
DeepSeek tasks from the dashboard, start the server with credentials from your
OpenCode config instead of the demo script:

```bash
hd-control serve --db .harnessdeck/control-live.db --port 8787 \
  --opencode-config path/to/opencode.jsonc
```

Then queue tasks in the browser with the harness picker. Credentials are read
at startup and never printed or stored in SQLite. Bind to `127.0.0.1` unless you
add `--token`; TLS and multi-user accounts are not implemented yet.

`dashboard_demo.py --seed-only` creates its demo tasks and exits without
starting the server.
