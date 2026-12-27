# HarnessDeck examples

Every example is **harness-neutral** and grouped by capability. Each accepts
`--harness mock` (default) or any registered real adapter (`openjiuwen`,
`claude`, `codex`, `deepseek`, `acp`); available harness names come from the
runtime registry. Set `HARNESSDECK_EXAMPLE_HARNESS` to change the default. Mock
needs no credentials; openJiuwen needs the optional extra and `OPENJIUWEN_*`
credentials; Claude needs the optional extra and Claude Code auth or
`ANTHROPIC_API_KEY`; Codex needs an external authenticated Codex CLI; DeepSeek
Harness needs the optional extra, an explicit `DSH_HOME`, and DeepSeek
credentials; ACP needs an external ACP agent command and that agent's own auth.
Some examples skip automatically when the selected harness does not advertise a
capability or supports the workflow.

Run them from `packages/harnessdeck` with the project virtual environment active.

## Harness prerequisites

### openJiuwen prerequisites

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

### Claude prerequisites

1. Install the optional adapter dependency:

   ```powershell
   python -m pip install -e ".[claude]"
   ```

2. Authenticate Claude Code CLI (existing login) **or** set
   `ANTHROPIC_API_KEY` in the environment. No API key is stored by the examples.
3. Optional variables:
   - `CLAUDE_MODEL` — model id; required by `model_control.py` and optional for
     other Claude examples
   - `CLAUDE_ALT_MODEL` — optional second model for `model_control.py` switching
   - `CLAUDE_CONFIG_DIR` — isolated Claude config/session directory

The `user_input` example is not supported on Claude because the adapter does not
advertise `USER_INPUT`; `turn_control.py` runs graceful + force abort on Claude
(steer and pause/resume are skipped).

### Codex prerequisites

1. Install the Codex CLI separately so `codex` is on `PATH` (or set
   `CODEX_BIN` to an explicit path). No HarnessDeck extra is required; the
   adapter speaks `codex app-server` JSON-RPC directly.
2. Authenticate Codex natively (existing ChatGPT login or API key in
   `CODEX_HOME`). No API key is stored by the examples.
3. Optional variables:
   - `CODEX_MODEL` — model id; overrides Codex's default model
   - `CODEX_BIN` — Codex executable path
   - `CODEX_HOME` — isolated Codex config/session home (inherited by the CLI)

`turn_control.py` runs steer, graceful abort, and force abort on Codex; pause/resume
is skipped. `model_control.py` discovers Codex models from the live `model/list`
catalog. The `user_input` example is not wired for the generic Codex profile:
Codex host user input comes from Codex's own `request_user_input` tool calls
(typically plan mode), not the generic `record_color` tool.

### DeepSeek Harness prerequisites

1. Install the optional adapter dependency:

   ```powershell
   python -m pip install -e ".[deepseek]"
   ```

   The adapter pins `deepseek-harness-sdk==0.3.0rc2` and the SDK provides the
   bundled DSH runtime binary.
2. Set an explicit DSH home (the adapter never uses `~/.dsh` implicitly):

   ```powershell
   $env:DSH_HOME = "C:\work\dsh-home"
   ```

3. Set DeepSeek credentials in the environment (or pass `api_key`/`base_url`
   in application config). No key is stored by the examples:

   ```powershell
   $env:DEEPSEEK_API_KEY = "sk-..."
   # optional: $env:DEEPSEEK_BASE_URL = "https://api.deepseek.com/anthropic"
   ```

   DSH's `deepseek-official` provider uses the DeepSeek Messages API. Omit
   `DEEPSEEK_BASE_URL` for the official default, or set the Messages API base
   (`https://api.deepseek.com/anthropic`); the OpenAI-compatible root returns
   HTTP 404 for DSH message requests.

4. Optional variables:
   - `DEEPSEEK_MODEL` - model id (adapter default `deepseek-v4-flash`)
   - `DEEPSEEK_PROVIDER` - provider id (adapter default `deepseek-official`)
   - `DEEPSEEK_REASONING_EFFORT` - optional reasoning effort
   - `DSH_BIN` - explicit `dsh` executable instead of the bundled runtime

`quickstart.py`, `checkpoint_resume.py`, `turn_control.py` (all capability
sections are skipped because steer/abort/pause are not advertised), and
`mcp/mcp_tools.py` work with `--harness deepseek`. `mcp_tools.py` generates a
temporary DSH `mcp-manager` patch for the portable MCP server. `host_tools.py`
and `model_control.py` are not wired for DeepSeek (no portable HostTools or
runtime model discovery/selection). `approvals.py` and `user_input.py` are also
not wired for the generic profile: DSH approvals and user questions are raised
by native DSH tools configured in the profile, not by the generic portable
`deploy`/`record_color` tools.

### ACP prerequisites

1. No HarnessDeck Python extra is required; the generic ACP adapter uses only
   the standard library. Install/configure any ACP-compatible agent separately
   (for example OpenCode: `opencode acp`).
2. Point the example profile at the agent command with either:
   - `ACP_COMMAND` as a JSON argv array, for example
     `["C:\\Users\\me\\AppData\\Roaming\\npm\\node_modules\\@opencode\\cli\\bin\\opencode.exe","acp"]`, or
   - `ACP_BIN` (executable name/path) plus optional `ACP_ARGS` as a JSON string
     array, for example `ACP_BIN=opencode` and `ACP_ARGS='["acp"]'`.
3. Keep the agent's own native authentication/environment. The adapter passes
   the merged environment through and never asks HarnessDeck for keys.

`quickstart.py`, `checkpoint_resume.py` (when the agent advertises
`sessionCapabilities.resume` or `loadSession`), `turn_control.py` (graceful
abort via `session/cancel` only; steer/pause/force skipped), and
`mcp/mcp_tools.py` work with `--harness acp`. `host_tools.py`,
`model_control.py`, `approvals.py`, and `user_input.py` are not wired for the
generic ACP profile: ACP agents execute their own tools and choose their own
model; permissions and form elicitation are agent-driven and are covered by the
fake-agent integration tests. The agent keeps its own default model; for
OpenCode a temporary `OPENCODE_CONFIG` setting `{"model": "deepseek/deepseek-flash"}`
was used during live validation.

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
  acp/                          # ACP agent template (not a --harness example script)
    minimal_agent.py            # runnable minimal ACP v1 agent for the acp adapter
    README.md                   # how to run/extend the template
  host/                         # end-to-end host application demo
    demo_host.py                # approvals + host-owned checkpoint file + resume in a new cycle
    README.md                   # what it shows and how to run it with real harnesses
```

`examples/acp/minimal_agent.py` is an agent-side template (configured through
`ACP_BIN`/`ACP_COMMAND`), analogous to `examples/mcp/mcp_add_server.py` on the
MCP side; `examples/acp/README.md` explains how to run it with
`--harness acp` and how to extend it into a real agent.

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
| Host user input (`USER_INPUT`) | `interactions/user_input.py` (mock + openJiuwen; Claude does not advertise it and the generic example is not wired for Codex's model-driven `request_user_input` tool, DeepSeek's native DSH question tools, or ACP form elicitation) |
| `STEER`, `GRACEFUL_ABORT`, `FORCE_ABORT`, `PAUSE_RESUME` | `interactions/turn_control.py` (each section is skipped when the harness does not advertise that capability) |
| MCP tools (`MCP_TOOLS`) | `mcp/mcp_tools.py` (only harnesses advertising the capability are offered) |
| Agent Skills | Adapter extension: openJiuwen `config["skills"]` / `config["remote_skills"]`, Claude `config["skills"]`; documented in the harness docs. No portable core skill contract yet, so no generic example |
| End-to-end host (approvals + checkpoint file + resume) | `host/demo_host.py` (offline with `mock`; real harnesses need `HOST_TOOLS` + `CHECKPOINT`, e.g. `openjiuwen`, `claude`, `codex`) |
| `STRUCTURED_OUTPUT` | Adapter config: `openjiuwen` and `codex` use `output_schema`; `claude` uses `output_format`. Documented in the harness guides; no generic portable example yet |
| `HOOKS`, `BUDGETS` | Claude supports them via adapter config (`hooks`, `max_budget_usd`/`task_budget`), documented in `docs/harnesses/claude.md`; other adapters do not advertise them |

## Where harness differences live

Harness-specific setup is owned by each adapter in an optional
`example_profile.py` module:

```text
src/harnessdeck/harnesses/mock/example_profile.py
src/harnessdeck/harnesses/openjiuwen/example_profile.py
src/harnessdeck/harnesses/claude/example_profile.py
src/harnessdeck/harnesses/codex/example_profile.py
src/harnessdeck/harnesses/deepseek/example_profile.py
src/harnessdeck/harnesses/acp/example_profile.py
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
python examples/host/demo_host.py --harness mock --reset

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
python examples/host/demo_host.py --harness openjiuwen --reset
python examples/mcp/mcp_tools.py                # auto-selects an MCP-capable harness

# Real Claude (PowerShell; authenticate Claude Code CLI or set ANTHROPIC_API_KEY)
python examples/basics/quickstart.py --harness claude
python examples/basics/host_tools.py --harness claude
$env:CLAUDE_MODEL = "claude-sonnet-5"           # needed by model_control.py
$env:CLAUDE_ALT_MODEL = "claude-opus-5"         # optional switching target
python examples/basics/model_control.py --harness claude
python examples/basics/checkpoint_resume.py --harness claude
python examples/interactions/approvals.py --harness claude
python examples/interactions/turn_control.py --harness claude  # graceful + force abort
python examples/mcp/mcp_tools.py --harness claude

# Real Codex (PowerShell; install + authenticate Codex CLI separately)
python examples/basics/quickstart.py --harness codex
python examples/basics/host_tools.py --harness codex
$env:CODEX_MODEL = "gpt-6.3-astra"             # optional model override
python examples/basics/model_control.py --harness codex
python examples/basics/checkpoint_resume.py --harness codex
python examples/interactions/approvals.py --harness codex
python examples/interactions/turn_control.py --harness codex  # steer + graceful/force abort; pause skipped
python examples/mcp/mcp_tools.py --harness codex

# Real DeepSeek Harness (PowerShell; install .[deepseek], set DSH_HOME + DEEPSEEK_API_KEY)
python examples/basics/quickstart.py --harness deepseek
$env:DEEPSEEK_MODEL = "deepseek-v4-flash"       # optional model override
python examples/basics/checkpoint_resume.py --harness deepseek  # uses a temporary DSH home
python examples/interactions/turn_control.py --harness deepseek # steer/abort/pause skipped
python examples/mcp/mcp_tools.py --harness deepseek

# Real ACP agent (PowerShell; no extra; configure any installed ACP agent command)
$env:ACP_BIN = "opencode"
$env:ACP_ARGS = '["acp"]'
# or: $env:ACP_COMMAND = '["C:\\path\\to\\agent.exe","acp"]'
python examples/basics/quickstart.py --harness acp
python examples/basics/checkpoint_resume.py --harness acp
python examples/interactions/turn_control.py --harness acp      # graceful abort only
python examples/mcp/mcp_tools.py --harness acp
```

The examples read openJiuwen credentials only from the environment and never
print or persist API keys.

## Model control sources

`list_models()` and `set_model()` use whatever source each adapter owns:

- Mock profile: two built-in ids (`mock-fast`, `mock-smart`); `model_control.py`
  selects the second and runs the turn.
- openJiuwen profile: `config["models"]` is `[OPENJIUWEN_MODEL_NAME]`, or
  `[OPENJIUWEN_MODEL_NAME, OPENJIUWEN_ALT_MODEL]` when the alternate is set.
  With one model the example prints `only one model configured; skipping
  set_model demo` and keeps using it. With two it selects the alternate and
  submits the next turn with it.
- Claude profile: requires `CLAUDE_MODEL` (sets `config["model"]`) and exposes
  `[CLAUDE_MODEL]` or `[CLAUDE_MODEL, CLAUDE_ALT_MODEL]`; no offline catalog
  query is performed.
- Codex profile: queries Codex's live `model/list` catalog through the app
  server (including advertised reasoning efforts) and selects the last listed
  model; `CODEX_MODEL` only sets the initial model.
- DeepSeek profile: not wired for `model_control.py`; provider/model/effort are
  startup route configuration (`DEEPSEEK_PROVIDER`, `DEEPSEEK_MODEL`,
  `DEEPSEEK_REASONING_EFFORT`) and the SDK exposes no runtime discovery or
  selection API.
- ACP profile: not wired for `model_control.py`; the agent chooses and
  configures its own model (for OpenCode, via its native config/environment).

Switching reuses the configured provider, base URL, and API key and only changes
the model name. For configured allowlists (openJiuwen/Claude), the alternate id
is not verified against the provider before switching; if the endpoint does not
serve it, the next model call fails. Codex validates the model/effort against
the catalog returned by `model/list`.

See `docs/harnesses/openjiuwen.md`, `docs/harnesses/claude.md`,
`docs/harnesses/codex.md`, `docs/harnesses/deepseek.md`,
`docs/harnesses/acp.md`, and `docs/harnesses/mock.md` for the full capability,
configuration, approval, checkpoint, and MCP reference.
