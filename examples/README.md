# HarnessDeck examples

Examples are split into **general** examples that teach the shared `Runtime`
API and **harness-specific** examples for features that only one adapter
exposes.

All examples share `common/rendering.py` for identical output: prompt line,
streamed answer, tool/approval/user-input notices, and a one-line result
summary. Run them from the repository root with the project virtual environment
active.

## General examples

Each accepts `--harness mock` (default) or `--harness openjiuwen`; set
`HARNESSDECK_EXAMPLE_HARNESS` to change the default. Mock needs no credentials.
openJiuwen needs the optional extra and `OPENJIUWEN_*` credentials.

| Example | Shows |
|---|---|
| `quickstart.py` | one streamed turn through `Runtime.open` + `send`/`turn_events` |
| `checkpoint_resume.py` | export a checkpoint, resume the same native session with `resume_policy="require"` |
| `approvals.py` | `ApprovalHandler` allow and deny paths (mock tool DSL or native openJiuwen tool + `require_tool_approval`) |
| `user_input.py` | `UserInputHandler` answering a question (mock `ask:` or native openJiuwen `ask_user` interrupt) |
| `models.py` | `list_models()` and `set_model()` (mock's two models or openJiuwen `models` config) |

Harness setup lives behind the small `if args.harness == "openjiuwen"` branch in
each example; everything after `Runtime.open` is harness-neutral. Shared helpers
in `common/`:

- `harnesses.py` - `--harness` argument, openJiuwen environment config, model ids.
- `openjiuwen_tools.py` - native openJiuwen tools/rails and log hygiene used by
  the openJiuwen branches.
- `rendering.py` - uniform event transcript printer.

To add another harness to the general examples, extend `HARNESS_CHOICES` and
add its profile branch; the Runtime workflow stays identical.

## Harness-specific examples: openJiuwen

These live under `examples/openjiuwen/` because they build native openJiuwen
SDK objects or adapter-specific configuration.

| Example | Shows |
|---|---|
| `native_tools.py` | native `LocalFunction`/`ToolCard` tool, `allowed_tools`, and host approval gate |
| `native_interrupts.py` | a native `AgentRail` raising a permission interrupt mapped to `ApprovalHandler` and resumed in the same turn |
| `mcp_tools.py` | portable stdio MCP server declaration and tool call (starts the shared `examples/servers/mcp_add_server.py`) |

Shared runnable helpers that are not adapter code live in their own folders:
`examples/common/` (Python helpers used by examples) and `examples/servers/`
(generic MCP demo servers that any adapter's MCP example can launch).

## Run

```powershell
# Mock / general (no credentials)
python examples/quickstart.py
python examples/checkpoint_resume.py
python examples/approvals.py
python examples/user_input.py
python examples/models.py

# Real openJiuwen (PowerShell)
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"

python examples/quickstart.py --harness openjiuwen
python examples/checkpoint_resume.py --harness openjiuwen
python examples/approvals.py --harness openjiuwen
python examples/user_input.py --harness openjiuwen
$env:OPENJIUWEN_ALT_MODEL = "deepseek-v4-pro"   # optional, for models.py switching
python examples/models.py --harness openjiuwen

python examples/openjiuwen/native_tools.py
python examples/openjiuwen/native_interrupts.py
python examples/openjiuwen/mcp_tools.py
```

The examples read credentials only from the environment and never print or
persist the API key. They require the optional extra:

```powershell
python -m pip install -e ".[openjiuwen]"
```

See `docs/harnesses/openjiuwen.md` and `docs/harnesses/mock.md` for the full
capability, configuration, approval, checkpoint, and MCP reference.
