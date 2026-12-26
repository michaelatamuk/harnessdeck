# HarnessDeck examples

Every example is **harness-neutral** and grouped by capability. Each accepts
`--harness mock` (default) or `--harness openjiuwen`; available harness names
come from the runtime registry. Set `HARNESSDECK_EXAMPLE_HARNESS` to change the
default. Mock needs no credentials; openJiuwen needs the optional extra and
`OPENJIUWEN_*` credentials.

Run them from the repository root with the project virtual environment active.

## openJiuwen prerequisites

Mock examples need no credentials beyond the base install. To run any example
with `--harness openjiuwen` (or `HARNESSDECK_EXAMPLE_HARNESS=openjiuwen`):

1. Install the optional adapter dependency:

   ```powershell
   python -m pip install -e ".[openjiuwen]"
   ```

2. Set the required variables in the environment **before** running the script:

   ```powershell
   $env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
   $env:OPENJIUWEN_API_KEY = "sk-..."
   $env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"
   ```

   These can be set per terminal session (`$env:...`, lost on close) or
   persistently for the Windows user with `setx NAME "value"` followed by a new
   terminal. They are read from the process environment at run time; examples
   do not load `.env` files.

3. Optional variables:

   - `OPENJIUWEN_MODEL_PROVIDER` (default `OpenAI`)
   - `OPENJIUWEN_VERIFY_SSL` (default `true`)
   - `OPENJIUWEN_ALT_MODEL` (used only by `model_control.py` to demonstrate
     switching)

If `OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`, or `OPENJIUWEN_API_BASE` is
missing, the openJiuwen example profile prints the missing names to stderr and
exits with code `2` before opening a session or calling a model.

This environment-variable requirement belongs to the example profile
(`src/harnessdeck/harnesses/openjiuwen/example_profile.py`), not to the adapter:
application code can pass `model_name`, `model_provider`, `api_key`, `api_base`,
`verify_ssl`, and `models` directly in `Runtime.open(..., config={...})`.

## Layout

```text
examples/
  README.md
  _shared/                      # generic helpers reused by all examples
    __init__.py
    cli.py                      # --harness arguments + adapter profile loader
    rendering.py                # uniform streamed transcript
    tools.py                    # portable HostTool demo factories
  basics/                       # core Runtime API
    quickstart.py               # first streamed turn
    host_tools.py               # portable HostTool via Runtime.open(tools=...)
    model_control.py            # list_models() and set_model()
    checkpoint_resume.py        # checkpoint export, resume in a new cycle, delete session
  interactions/                 # host interactions and turn control
    approvals.py                # ApprovalHandler allow / deny
    user_input.py               # UserInputHandler question + answer
    turn_control.py             # steer, graceful/force abort, pause/resume (capability-gated)
  mcp/                          # Model Context Protocol
    mcp_tools.py                # portable McpServerSpec via Runtime.open(mcp_servers=...)
    mcp_add_server.py           # generic stdio MCP demo server used by mcp_tools.py
```

Every folder has at least two files; shared helpers live in `_shared/` and
contain no harness names. Each example script only does the common workflow:
create `Runtime`, load a scenario, call `Runtime.open`, and stream output.

## Capability coverage

| Capability / host service | Example |
|---|---|
| Plain streaming turn | `basics/quickstart.py` |
| Portable host tools (`HOST_TOOLS`) | `basics/host_tools.py` |
| Model discovery and selection | `basics/model_control.py` |
| Checkpoint / persistent session / session deletion | `basics/checkpoint_resume.py` |
| Host approvals (`TOOL_APPROVAL`) | `interactions/approvals.py` |
| Host user input (`USER_INPUT`) | `interactions/user_input.py` |
| `STEER`, `GRACEFUL_ABORT`, `FORCE_ABORT`, `PAUSE_RESUME` | `interactions/turn_control.py` (each section is skipped when the harness does not advertise that capability) |
| MCP tools (`MCP_TOOLS`) | `mcp/mcp_tools.py` (only harnesses advertising the capability are offered) |
| Local openJiuwen Agent Skills | Adapter extension via `config["skills"]`, documented in `docs/harnesses/openjiuwen.md`; there is no portable core skill contract yet, so no generic example |
| `HOOKS`, `STRUCTURED_OUTPUT`, `BUDGETS` | No example: not implemented by `mock` or `openjiuwen` and not part of the current core contract |

## Where harness differences live

Harness-specific setup is owned by each adapter in an optional
`example_profile.py` module:

```text
src/harnessdeck/harnesses/mock/example_profile.py
src/harnessdeck/harnesses/openjiuwen/example_profile.py
```

`_shared.cli.load_scenario(runtime, harness, name, **options)` loads that module
and calls `scenario(name, **options)`; the returned `open_kwargs` are passed to
`Runtime.open`. Profiles own credentials/model config, default prompts, and any
native helper one harness needs (for example the openJiuwen ask-user rail).

## Adding a new harness

1. Implement the adapter under `src/harnessdeck/harnesses/<name>/` and register
   it (built-in registry or entry point).
2. Optionally add `<name>/example_profile.py` with `scenario(name, **options)`
   returning `{"open_kwargs": {...}, "prompts": (...)}` for the workflows that
   harness supports.
3. **No example script, shared helper, or README path needs editing.** The
   harness appears in `--harness` choices automatically, and capability-filtered
   examples such as `mcp/mcp_tools.py` include it only when its `HarnessInfo`
   advertises the needed capability.

## Run

```powershell
# Mock / general (no credentials)
python examples/basics/quickstart.py
python examples/basics/host_tools.py
python examples/basics/model_control.py
python examples/basics/checkpoint_resume.py
python examples/interactions/approvals.py
python examples/interactions/user_input.py
python examples/interactions/turn_control.py

# Real openJiuwen (PowerShell)
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"

python examples/basics/quickstart.py --harness openjiuwen
python examples/basics/host_tools.py --harness openjiuwen
$env:OPENJIUWEN_ALT_MODEL = "deepseek-v4-pro"   # optional, for model_control.py switching
python examples/basics/model_control.py --harness openjiuwen
python examples/basics/checkpoint_resume.py --harness openjiuwen
python examples/interactions/approvals.py --harness openjiuwen
python examples/interactions/user_input.py --harness openjiuwen
python examples/interactions/turn_control.py --harness openjiuwen  # steer + abort; pause/force skipped
python examples/mcp/mcp_tools.py                # auto-selects an MCP-capable harness
```

The examples read openJiuwen credentials only from the environment and never
print or persist the API key.

## Model control is configured, not discovered

`list_models()` and `set_model()` operate on the model allowlist supplied in
adapter config (`config["models"]`), not on a provider's model catalog.
openJiuwen has no built-in model, so every openJiuwen example scenario configures
one.

- Mock profile: two built-in ids (`mock-fast`, `mock-smart`); `model_control.py`
  selects the second and runs the turn.
- openJiuwen profile: `config["models"]` is `[OPENJIUWEN_MODEL_NAME]`, or
  `[OPENJIUWEN_MODEL_NAME, OPENJIUWEN_ALT_MODEL]` when the alternate is set.
  With one model the example prints `only one model configured; skipping
  set_model demo` and keeps using it. With two it selects the alternate and
  submits the next turn with it.

Switching reuses the configured provider, base URL, and API key and only changes
the model name. The alternate id is not verified against the provider before
switching; if the endpoint does not serve it, the next model call fails.

See `docs/harnesses/openjiuwen.md` and `docs/harnesses/mock.md` for the full
capability, configuration, approval, checkpoint, and MCP reference.
