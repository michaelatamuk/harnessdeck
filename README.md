# HarnessDeck

**One control deck for every agent harness.**

HarnessDeck is an independent Python control plane for running different agent
harnesses behind one contract. A caller works with the same session, turn,
event, approval, and checkpoint concepts regardless of which harness adapter
executes the work.

> **Status: v0.1.x with four native harness adapters plus a generic ACP
> adapter.** The core contract, shared supervisor, deterministic `mock` adapter,
> **openJiuwen ReActAgent adapter**, **Claude Agent SDK adapter**, **Codex
> app-server adapter**, **DeepSeek Harness adapter** (developer preview), the
> **generic ACP adapter** (live-validated with OpenCode), packaged conformance
> suite, and `hd` CLI are implemented.

```
C:\workspace\openjiuwen-trc\harnessdeck
```

## Quick start (Windows, PowerShell)

```powershell
cd C:\workspace\openjiuwen-trc\harnessdeck
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

hd harnesses
hd capabilities mock
hd run --harness mock "hello harness"
hd run --harness mock --json "hello harness"

pytest
ruff check src tests examples
mypy src\harnessdeck
```

`hdeck` is an alias for `hd`; `python -m harnessdeck ...` works too.

For the openJiuwen harness adapter, install its optional dependency:

```powershell
python -m pip install -e ".[openjiuwen]"
```

For the Claude harness adapter, install its optional dependency:

```powershell
python -m pip install -e ".[claude]"
```

The Codex harness adapter needs no Python extra: install the Codex CLI
separately (`codex` on `PATH` or `config["codex_bin"]`) and authenticate it
natively. See [docs/harnesses/codex.md](docs/harnesses/codex.md).

For the DeepSeek Harness adapter, install its optional dependency and seed an
explicit DSH home plus DeepSeek credentials:

```powershell
python -m pip install -e ".[deepseek]"
$env:DSH_HOME = "C:\work\dsh-home"
$env:DEEPSEEK_API_KEY = "sk-..."
```

The adapter pins `deepseek-harness-sdk==0.3.0rc2`, never uses `~/.dsh`
implicitly, and advertises only the features the SDK exposes. See
[docs/harnesses/deepseek.md](docs/harnesses/deepseek.md).

The generic ACP adapter needs no Python extra: it speaks ACP v1 JSON-RPC over
stdio directly. Configure an ACP agent command (`config["acp_command"]`, or
`acp_bin` + `acp_args`), e.g. `opencode acp`. See
[docs/harnesses/acp.md](docs/harnesses/acp.md).

## Python API

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()  # built-in harnesses: mock, openjiuwen, claude, codex, deepseek, acp

    async with await runtime.open(
        "mock",
        agent_name="demo",
        workspace=".",
    ) as session:
        result = await session.run("remember cobalt")
        print(result.final_text)          # Stored: cobalt
        checkpoint = await session.export_checkpoint()

    # Resume the same native session in a new harness cycle.
    async with await runtime.open(
        "mock",
        checkpoint=checkpoint,
        resume_policy="require",
    ) as resumed:
        result = await resumed.run("recall")
        print(result.final_text)          # Memory: cobalt


asyncio.run(main())
```

For streaming, use `send` plus `turn_events`:

```python
receipt = await session.send("hello harness")
async for envelope in session.turn_events(receipt.turn_id):
    print(envelope.payload)
```

## Harness adapters

| Harness | Status | Highlights |
|---|---|---|
| `mock` | Built in, fully tested | Streaming, steer, abort, pause/resume, tool lifecycle, approvals, user input, checkpoint/resume, model selection |
| `openjiuwen` | Implemented, integration-tested, live-tested | Real openJiuwen `ReActAgent`; streaming, usage, native + MCP tools (stdio and Streamable HTTP), tool lifecycle, steering, graceful abort, host approvals and user input, model/reasoning selection, local + remote skills, durable SQLite checkpoint/resume/delete, structured/safe errors |
| `claude` | Implemented, fake-SDK conformance-tested, live opt-in | Claude Agent SDK (`ClaudeSDKClient`); streamed text/reasoning, HostTool in-process MCP, portable MCP, approvals via `can_use_tool`, hooks, agents/skills/sandbox config, structured output/budgets config, session resume/fork/delete, session_store, model + effort selection, graceful + force abort; steering/pause/user input not advertised |
| `codex` | Implemented, fake app-server conformance-tested, live opt-in | Direct `codex app-server --listen stdio://` JSON-RPC (CLI 0.180.0 protocol); thread start/resume/fork/delete, streaming text/reasoning, portable MCP, HostTool dynamic tools, command/file/dynamic approvals, user input, model discovery + per-turn model/effort, structured output, steer, graceful + force abort, cumulative usage; pause/budgets/hooks not advertised |
| `deepseek` | Implemented (preview), fake DSH JSON-RPC runtime conformance-tested, live opt-in | Official `deepseek-harness-sdk==0.3.0rc2` launching the bundled DSH runtime; streamed text/reasoning, tool lifecycle, subagent/raw events, usage, checkpoint/resume with explicit `dsh_home` + profile identity, portable MCP via per-cycle temporary `mcp-manager` patch, host approvals via `approval/request`, native user questions via `on_user_question`, safe error classification; steer/abort/pause/delete/HostTools/model selection/structured output/budgets/hooks not advertised |
| `acp` | Implemented, fake ACP v1 agent conformance-tested, live-validated with OpenCode | Generic Agent Client Protocol v1 over stdio JSON-RPC for OpenCode, Gemini CLI, OpenHands, Goose, and peers; streamed text/thought, tool calls/updates, plan/raw updates, usage/context metadata, checkpoints via `session/resume` or `session/load`, `session/delete`, portable MCP (stdio + capability-gated HTTP), graceful abort via `session/cancel`, host approvals via `session/request_permission`, user input via form `elicitation/create`, fs read/write callbacks confined to session roots, agent auth methods; no steer/force abort/pause/HostTools/model selection/structured output/budgets/hooks, no ACP v2 preview |

Each adapter lives under `src/harnessdeck/harnesses/<name>/` and is imported
lazily. See [docs/architecture.md](docs/architecture.md) for the contract and
harness mapping, and
[docs/harness-adapters.md](docs/harness-adapters.md) for how to write and
register a new adapter.

### openJiuwen harness adapter

The adapter is independent code that uses the public openJiuwen SDK when
installed. It is tested against both openJiuwen `0.1.19` and `0.1.23.post1`,
including opt-in live tests against DeepSeek V4 Flash.

Current capabilities: `steer`, `graceful_abort`, `checkpoint` /
`persistent_session` (durable SQLite store), `delete_session`, `host_tools`,
`mcp_tools` (portable stdio/Streamable HTTP declarations or native
`McpServerConfig`), `model_discovery` / `model_selection` for configured models
and reasoning efforts, local and GitHub remote Agent Skills, optional host
`tool_approval` and `user_input` handlers, safe error classification, and
log/stdout hygiene.

`pause_resume`, structured output, budgets, and skills/templates remain
unsupported and are documented in
[`docs/harnesses/openjiuwen.md`](docs/harnesses/openjiuwen.md).

```python
import os

from harnessdeck import Runtime
from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

add = LocalFunction(
    card=ToolCard(
        name="add",
        description="Add two numbers.",
        input_params={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    ),
    func=lambda a, b: a + b,
)

async def main() -> None:
    runtime = Runtime()
    async with await runtime.open(
        "openjiuwen",
        agent_name="math-agent",
        workspace=".",
        instructions="Use tools when they help.",
        config={
            "model_name": "your-model",
            "model_provider": "OpenAI",
            "api_key": os.environ["OPENJIUWEN_API_KEY"],
            "api_base": os.environ["OPENJIUWEN_API_BASE"],
            "verify_ssl": True,
            "max_iterations": 5,
            "tools": [add],              # native openJiuwen tools
            "mcp_servers": [             # optional MCP servers
                {"name": "fixture", "transport": "stdio", "command": ["python", "server.py"]},
            ],
            # "checkpoint_db_path": r"C:\data\oj-checkpoints.db",  # optional override
        },
    ) as session:
        result = await session.run("Use the add tool to compute 12 + 30.")
        print(result.final_text)
```

Checkpoint resume uses the same contract as any harness adapter:

```python
checkpoint = await session.export_checkpoint()
# Reuse the same adapter config, including checkpoint_db_path when it is not the default.
async with await runtime.open(
    "openjiuwen",
    checkpoint=checkpoint,
    resume_policy="require",
    config=config,
) as resumed:
    ...
```

Common config keys can also come from `OPENJIUWEN_*` environment variables;
generic `API_KEY`/`MODEL_NAME` names are intentionally ignored. Set
`require_tool_approval=True` and pass `approvals=handler` to gate every tool
call through the host, `allowed_tools=[...]` to filter tools, `models=[...]` to
enable model switching, and `rails=[...]` to register native openJiuwen rails.
See [`docs/harnesses/openjiuwen.md`](docs/harnesses/openjiuwen.md) for the full
configuration table, interaction semantics, checkpoint trust rules, logging,
and current limitations.

Building native tools imports openJiuwen before the harness opens, and
openJiuwen logs INFO records to stdout by default. For clean program output call
`OpenJiuwenLogging.apply(console_logs=False)` (exported from
`harnessdeck.harnesses.openjiuwen`) before importing openJiuwen tool classes, or
pass `log_dir`/`console_logs` in the adapter config.

### DeepSeek Harness adapter

The `deepseek` adapter is independent code that wraps the pinned public
`deepseek-harness-sdk` Python package when its optional extra is installed. The
SDK launches the bundled DSH runtime subprocess; the adapter runs the blocking
SDK calls in worker threads, maps notifications in wire order, and owns all
HarnessDeck-facing config, checkpoints, MCP patches, approvals, and user
questions.

Current capabilities: `checkpoint` / `persistent_session` (native DSH session
under an explicit `dsh_home` + `profile`), `mcp_tools` (portable
stdio/Streamable HTTP declarations converted to a temporary DSH
`mcp-manager` patch), optional host `tool_approval` (native DSH
`approval/request`) and `user_input` (SDK `on_user_question`). Streamed text
and reasoning deltas, tool call/result lifecycle, subagent/raw events, usage,
and safe error classification are implemented. Token steering, graceful/force
abort, pause/resume, session deletion, portable HostTools, runtime model
selection/discovery, structured output, budgets, and hook callbacks are not
exposed by the SDK and are not advertised; unsupported operations raise
`UnsupportedCapabilityError`. Portable HostTools raise `ConfigurationError`.

```python
import os

from harnessdeck import Runtime


async def main() -> None:
    async with await Runtime().open(
        "deepseek",
        agent_name="deepseek-demo",
        workspace=".",
        config={
            "dsh_home": os.environ["DSH_HOME"],
            "provider": "deepseek-official",
            "model": "deepseek-v4-flash",
            "reasoning_effort": "low",
        },
    ) as session:
        result = await session.run("Reply with exactly: deepseek ok")
        print(result.final_text)


asyncio.run(main())
```

`DEEPSEEK_API_KEY` and optional `DEEPSEEK_BASE_URL` are inherited from the
environment or passed via `config["api_key"]` / `config["base_url"]` (hidden
from `repr`, checkpoints, and events). The `deepseek-official` provider uses
the DeepSeek Messages API: omit the base URL for the official default, or use
the Messages API base (`https://api.deepseek.com/anthropic`) when overriding
it. Details, protocol mapping, error table, MCP patch format, and limitations
are in [`docs/harnesses/deepseek.md`](docs/harnesses/deepseek.md).

### Generic ACP adapter

The `acp` adapter is a pure-Python (standard library only) ACP v1 client over
stdio. It launches one configured ACP agent subprocess per harness cycle and
speaks newline-delimited JSON-RPC 2.0 directly, so any ACP-compatible coding
agent can be used without a dedicated adapter. It negotiates agent capabilities
from `initialize` and fails loudly for unsupported versions or unadvertised
features.

Current capabilities: `graceful_abort` (`session/cancel`), `checkpoint` /
`persistent_session` (`session/resume` preferred, else `session/load`),
`delete_session` (`session/delete`, when advertised), `mcp_tools` (portable
stdio/Streamable HTTP declarations mapped to ACP `mcpServers`), optional host
`tool_approval` (`session/request_permission`) and `user_input` (form
`elicitation/create`), plus client `fs/read_text_file` and `fs/write_text_file`
callbacks confined to the session workspace roots. Prompt turns stream answer
and thought chunks, tool lifecycle, plan/raw updates, and context/cost usage.
Steering, forced abort, pause/resume, portable HostTools, runtime model
selection/discovery, structured output, budgets, hook callbacks, terminal
callbacks/auth, URL elicitation, and ACP v2 preview are not exposed by this
adapter; unsupported contract operations raise `UnsupportedCapabilityError`.

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    async with await Runtime().open(
        "acp",
        agent_name="acp-demo",
        workspace=".",
        config={"acp_command": ("opencode", "acp")},  # or acp_bin + acp_args
    ) as session:
        result = await session.run("Reply with exactly: acp ok")
        print(result.final_text)


asyncio.run(main())
```

Agents keep their own native auth/environment; on Windows a `PATH`-resolved
`.cmd` shim or absolute executable path works.

Details, negotiated capabilities, protocol mapping, error table, live
validation with OpenCode `2.1.4`, and limitations are in
[`docs/harnesses/acp.md`](docs/harnesses/acp.md).

## Examples

`examples/` contains harness-neutral, feature-grouped examples that accept
`--harness mock` (default) or any registered harness (`openjiuwen`, `claude`,
`codex`, `deepseek`, `acp`); see
[`examples/README.md`](examples/README.md). Mock needs no credentials.
openJiuwen examples require `python -m pip install -e ".[openjiuwen]"` and read
`OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`, and `OPENJIUWEN_API_BASE` from the
environment at run time (optionally `OPENJIUWEN_MODEL_PROVIDER`,
`OPENJIUWEN_VERIFY_SSL`, and, for `model_control.py` switching,
`OPENJIUWEN_ALT_MODEL`).

## CLI

| Command | Purpose |
|---|---|
| `hd harnesses` | List available harnesses |
| `hd capabilities [harness]` | Show protocol capabilities and host requirements |
| `hd run [--harness mock] [--json] [--approve-tools] <prompt>` | Run one turn |
| `hd --version` | Show version |

In human mode, answer text goes to stdout; tool and failure notices go to
stderr. `--json` emits one JSON event envelope per line on stdout.

To use `hd run --harness openjiuwen`, set `OPENJIUWEN_MODEL_NAME`,
`OPENJIUWEN_API_KEY`, and `OPENJIUWEN_API_BASE` (and optionally
`OPENJIUWEN_MODEL_PROVIDER`, `OPENJIUWEN_VERIFY_SSL`, or
`OPENJIUWEN_CHECKPOINT_DB`). Generic `API_KEY`/`MODEL_NAME` variables are not
inherited.

## Mock harness command language

The mock harness is deterministic and never calls a model. It exists to
exercise the contract, CLI, and examples.

| Input | Behaviour |
|---|---|
| `hello` | Streams `Echo: hello` |
| `remember cobalt` / `recall` | Stores or reads session memory (survives checkpoints) |
| `slow 0.02 40` | Emits 40 timed chunks; supports `STEER`, pause/resume, and abort |
| `tool:echo {"value": 7}` | Emits matching tool STARTED/COMPLETED events |
| `tool:guarded {"approval": true}` | Requests host approval; fails closed without a handler |
| `ask:Your question` | Requests a `UserInputHandler` answer |
| `fail boom` | Produces a structured FAILED turn without killing the session |

See [`docs/harnesses/mock.md`](docs/harnesses/mock.md) for pause/resume,
approval, and user-input semantics.

## Core contract at a glance

- **Harness adapter** (`HarnessAdapter`): static `HarnessInfo` and `create(config)`.
- **Harness** (`Harness`): one single-agent cycle with `start`, `stop`, `send`,
  `abort`, `events`, `turn_events`, `export_checkpoint`, and optional pause,
  model discovery, and model selection.
- **State machine:** `NEW -> IDLE <-> RUNNING -> STOPPED`, plus `PAUSED`
  (`RUNNING <-> PAUSED` for pause-capable adapters) and `FAILED` for supervisor
  failure.
- **Turns:** `send` returns immediately with a `SendReceipt`. A turn emits one
  `STARTED` event, ordered output/tool/usage events, and exactly one terminal
  `FINISHED`, `ABORTED`, or `FAILED` event carrying a `TurnResult`.
- **Events:** one single-consumer, bounded, ordered stream. `turn_events()` is
  a finite convenience view over the same channel. Unknown harness payloads
  travel in `RawEvent(harness=..., name=..., data=...)`.
- **Host interactions:** approval and user-input callbacks are separate from
  observation events, cancel on abort, and fail closed when no handler is
  configured.
- **Portable host resources:** `Runtime.open(..., tools=[HostTool(...)],
  mcp_servers=[McpServerSpec(...)])` passes adapter-independent tool and MCP
  declarations through `HarnessContext`; adapters bridge them to native
  objects, with native config objects still available as an escape hatch.
- **Checkpoints:** opaque, versioned, harness-owned resume tokens. Hosts store
  and return them; they never interpret native harness state.

## Project layout

Folders stay small: one primary class per module, and a package is split into
meaningful subpackages once it grows beyond roughly six modules.

```text
src/harnessdeck/
  core/                      # adapter-independent contracts
    enums/
      lifecycle/             # HarnessState, ResumePolicy, TurnStatus
      operations/            # Capability, HostCapability, AbortMode, DeliveryMode, McpTransport
    errors/
      harness/               # adapter and registry lookup errors
      system/                # config, protocol, state, checkpoint errors
      harness_deck_error.py
    events/
      envelope/              # EventEnvelope, EventPayload, RawEvent
      lifecycle/             # TurnLifecycle, LifecyclePhase, TurnPhase, StateChanged
      output/                # OutputEvent + channel/kind/operation enums
      activity/              # ToolEvent, ItemEvent
      telemetry/             # DiagnosticEvent, UsageEvent
      codec.py
    interactions/
      approvals/             # approval request/response/handler + policies
      user_inputs/           # user-input request/response/handler
    models/
      harness/               # HarnessContext, HarnessInfo, HarnessInput, new_context
      mcp/                   # McpServerSpec portable MCP declarations
      model/                 # ModelOption, ModelSelection
      tools/                 # HostTool portable host tools
      turn/                  # SendReceipt, TurnError, TurnResult, Usage
      checkpoint.py, constants.py
    protocols/               # Harness, HarnessAdapter
  runtime/
    facade/                  # Runtime, RuntimeSession
    supervision/             # BaseHarness, ActiveTurn, EventChannel, Emit,
                             # checkpoint policy, turn results
    registry.py              # HarnessRegistry, entry-point discovery
  harnesses/                 # one package per harness
    acp/
      adapter.py, harness.py, connection.py, metadata.py, example_profile.py
      config/                # AcpConfig + scalar/collection/MCP field parsers
      interactions/          # request_permission, elicitation form, fs callbacks
      options/               # initialize/session params, MCP mapping, prompt blocks
      session/               # session planner (new/resume/load), checkpoint identity
      streaming/             # update mapper, tool mapping, result builder, turn runner, errors
      transport/             # ACP stdio JSON-RPC process, launcher, process-tree kill
      support/               # constants, serialization/redaction
    claude/
      adapter.py, harness.py, connection.py, model_controls.py, metadata.py, example_profile.py
      config/                # ClaudeConfig + field parsers (config/fields/)
      options/               # option builder, MCP/HostTool config, hooks, permissions
      session/               # resume validation, session planning, deletion
      streaming/             # message/stream mappers, result builder, turn runner, errors
      support/               # lazy SDK loader, serialization, constants
    codex/
      adapter.py, harness.py, connection.py, model_controls.py, metadata.py, example_profile.py
      app_server/            # codex app-server JSON-RPC stdio client, launcher
      config/                # CodexConfig + field parsers (config/fields/)
      options/               # thread/turn params, MCP config, dynamic tools, input items
      requests/              # approval, user-input, dynamic-tool, router bridges
      session/               # start/resume/fork planning, checkpoint settings restore
      streaming/             # notification mapper, tool events, usage, result builder, runner
      support/               # constants, serialization/redaction, version checks
    deepseek/
      adapter.py, harness.py, connection.py, metadata.py, example_profile.py
      config/                # DeepSeekConfig + scalar/collection/MCP field parsers
      interactions/          # approval/request thread bridge, native user-question bridge
      options/               # SDK runtime kwargs/env, prompt blocks, MCP patch workspace
      session/               # start/resume planner, checkpoint identity/data helpers
      streaming/             # notification mapper, tool events, result builder, runner, errors
      support/               # pinned lazy SDK loader, serialization/redaction, constants
    mock/
      adapter.py, harness.py, session_state.py, metadata.py
    openjiuwen/
      adapter.py, config.py, config_parser.py, harness.py, metadata.py
      checkpoint/            # store trust/fingerprints, validation, shared pool, disposal
      mcp/                   # OpenJiuwenMcpServer, McpServerRegistrar
      streaming/             # frame mapper, turn runner, interactions, error classification
        rails/               # native openJiuwen tool-observation + approval/policy rails
      support/               # SDK loader, Runner lease, logging, serialization, constants
  testing/                   # reusable conformance kit: profile contract, checks, assertions
  cli/                       # hd / hdeck
docs/
  plan.md              # detailed checklist backlog and self-critique
  architecture.md
  harness-adapters.md
  adr/0001-core-contract.md
  adr/0002-harness-adapter-naming.md
  harnesses/mock.md
  harnesses/openjiuwen.md
  harnesses/claude.md
  harnesses/codex.md
  harnesses/deepseek.md
  harnesses/acp.md
tests/
  contract/    # packaged conformance suite against mock + mock-specific behavior tests
  unit/        # event codec, registry/runtime, CLI, config, checkpoint, lease, logging
  integration/
    fixtures/  # fake OpenAI server (HTTP/TLS), stdio/HTTP MCP fixtures, fake Claude SDK, fake Codex app-server, fake DSH runtime, fake ACP agent
    openjiuwen/ # real openJiuwen integration tests + opt-in live DeepSeek tests
    claude/     # fake-SDK integration/conformance tests + opt-in live Claude tests
    codex/      # fake app-server integration/conformance tests + opt-in live Codex tests
    deepseek/   # fake DSH JSON-RPC runtime integration/conformance tests + opt-in live DSH tests
    acp/        # fake ACP agent integration/conformance tests + opt-in live ACP agent tests
examples/      # feature-grouped generic --harness examples; adapter-owned example_profile.py modules
```

## Independence

HarnessDeck does not import or vendor openJiuwen, Claude, Codex, or DeepSeek
code. Its core has **no runtime dependencies outside the Python standard
library**. Each harness adapter imports its vendor SDK lazily and owns its
optional dependency extra.

## Roadmap

The detailed, checkbox-driven backlog with acceptance criteria and a self-critique
lives in [`docs/plan.md`](docs/plan.md). Summary:

1. Add JSON-RPC/HTTP transport and a multi-session runtime service.
2. Extend the contract with session `fork`, `list`, `delete`, budgets, and
   durable event replay; evaluate framework-style adapters (Workstream G2).
3. Expand real-agent live validation beyond OpenCode (Gemini CLI, OpenHands,
   Goose, etc.) and add CI/release packaging.

## License

Not selected yet. Add a `LICENSE` file before any external release.
