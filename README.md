<a id="top"></a>

<p align="center">
  <img src="packages/harnessdeck/docs/assets/logo.svg" width="76" height="76" alt="HarnessDeck logo">
</p>

<h1 align="center">HarnessDeck</h1>

<p align="center">
  <strong>One Runtime API for Claude Code, Codex, DeepSeek, openJiuwen, and more.</strong>
</p>

<p align="center">
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/core-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/core-ci.yml/badge.svg?branch=main" alt="Core CI status"></a>
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/control-ci.yml/badge.svg?branch=main" alt="Control CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" alt="License: MIT"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#supported-harnesses"><img src="https://img.shields.io/badge/harnesses-7-4F46E5?style=flat-square" alt="Harnesses: 7"></a>
  <a href="#why-harnessdeck"><img src="https://img.shields.io/badge/conformance-28_checks-0891B2?style=flat-square" alt="Conformance checks: 28"></a>
</p>

<p align="center">
  Use the runtime library directly — or run the team control room on top.
</p>

<p align="center">
  <a href="#why-harnessdeck">Why HarnessDeck?</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#supported-harnesses">Harnesses</a> ·
  <a href="#capabilities-at-a-glance">Capabilities</a> ·
  <a href="#two-layers">Core &amp; Control</a> ·
  <a href="#examples">Examples</a> ·
  <a href="#documentation">Docs</a>
</p>

HarnessDeck is a Python control plane for agent harnesses. It wraps Claude Code, Codex, DeepSeek, openJiuwen, and any ACP v1 agent behind one shared Runtime API, so your application integrates once and uses supported harness capabilities through shared sessions, streaming events, host tools, MCP servers, portable skills, approvals, and checkpoints.

Each adapter wraps a native SDK, CLI, or protocol — keeping the harness's own models, tools, and authentication — and fails loudly when an operation isn't supported. It is not an agent framework or a model gateway.

HarnessDeck comes in two layers: **[HarnessDeck Core](packages/harnessdeck/README.md)** is the runtime library, and **[HarnessDeck Control](packages/harnessdeck-control/README.md)** is an optional management app for teams that want a shared task queue, approval inbox, checkpoints, schedules, and audit on top of it.

Three parts make Core work: your application, HarnessDeck's Runtime API and shared contract, and the adapters that wrap native SDKs, CLIs, or protocols.

<p align="center">
  <img src="packages/harnessdeck/docs/assets/architecture.svg" alt="Three parts: your app; HarnessDeck's Runtime API and shared contract for sessions, streaming, host tools, MCP, approvals, and checkpoints; and five adapters for Claude Code, Codex, DeepSeek, openJiuwen, and ACP." width="100%">
</p>

## Why HarnessDeck

Most teams start with one harness. Then a second need appears: another model, an evaluation suite, a customer's preferred agent, a fallback, or a cheaper runtime. Without a shared layer, each new harness means another integration for sessions, events, tools, approvals, and checkpoints. HarnessDeck gives your application one Runtime API to build against, so adding a supported harness becomes an adapter setup step.

<p align="center">
  <img src="packages/harnessdeck/docs/assets/why-problem.svg" alt="Without HarnessDeck, your app needs five separate integrations for Claude Code, Codex, DeepSeek, openJiuwen, and ACP. With HarnessDeck, your app connects once to one Runtime API and its adapters connect to all five harnesses." width="100%">
</p>

Your app makes the same calls for every harness: start and resume sessions, stream messages, offer your tools, connect MCP servers, ask for approval, and save checkpoints. Each harness keeps its own sign-in, models, and tools, and still runs the agent itself.

<p align="center">
  <img src="packages/harnessdeck/docs/assets/why-boundary.svg" alt="Same calls from your app — start a session, stream messages, offer your tools, connect MCP servers, ask before acting, save a checkpoint — handled by HarnessDeck. Each harness keeps its own sign-in, models, tools, and runs the agent itself: Claude Code, Codex, DeepSeek, openJiuwen, and ACP. HarnessDeck connects your app to each harness; it does not replace the harness." width="100%">
</p>

Every harness reports progress in its own format. HarnessDeck adapters translate that into one ordered stream of the same event types — turn start and finish, answer text, tool calls, usage, and native passthrough — so your app reads one stream regardless of which harness produced it.

<p align="center">
  <img src="packages/harnessdeck/docs/assets/why-events.svg" alt="Each harness's native events — Claude Code StreamEvent and ToolUseBlock, Codex item/agentMessage/delta, DeepSeek tool/call and session.event, openJiuwen llm_output and harnessdeck.tool_call, ACP session/update and tool_call — converge into one shared event stream of the same types: TurnLifecycle, OutputEvent, ToolEvent, UsageEvent, ItemEvent, DiagnosticEvent, and RawEvent." width="100%">
</p>

**Is HarnessDeck for you?**

- **Good fit:** your app uses or expects more than one harness, wants the same approvals and saved progress across them, or wants to switch harnesses without a rewrite.
- **Probably not:** you use one harness and its SDK is enough, or you want a full agent framework or model gateway — HarnessDeck is neither.

## Quick start

From the repository root with Python 3.11+:

```bash
git clone https://github.com/michaelatamuk/harnessdeck.git
cd harnessdeck
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e "packages/harnessdeck[dev]"            # add [claude], [deepseek], or [openjiuwen] when needed
pip install -e "packages/harnessdeck-control[dev]"    # optional: HarnessDeck Control
```

Core has no required runtime dependencies; install adapter extras only for the harnesses you use.

With [Codex CLI installed and authenticated](packages/harnessdeck/docs/harnesses/codex.md) (no Python extra needed):

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("codex", workspace=".") as session:
        result = await session.run("Summarize this repository.")
        print(result.final_text)


asyncio.run(main())
```

Swap `"codex"` for `"claude"`, `"deepseek"`, `"openjiuwen"`, or `"acp"` after that adapter's setup. HarnessDeck code that uses shared capabilities stays the same; unsupported operations fail with a typed error.

```bash
hd harnesses                   # list registered adapters
hd capabilities codex          # see exactly what this harness supports
hd run --harness codex "Reply with exactly: hello harness"
```

Add `--json` to `hd run` for newline-delimited JSON events. `hdeck` and `python -m harnessdeck` are aliases for `hd`.

> [!TIP]
> **No model credentials yet?** `hd run --harness mock "hello harness"` runs the built-in deterministic test harness for a zero-setup smoke test. It is meant for tests, demos, and offline contract checks; real work runs on the adapters above.

### Run the Control dashboard (optional)

```bash
hd-control serve --host 127.0.0.1 --port 8765 --db .harnessdeck/control.db --workers 2
# open http://127.0.0.1:8765
```

Add `--token "..."` (or `HARNESSDECK_CONTROL_TOKEN`) for shared-token API auth, and `--opencode-config path/to/opencode.jsonc` to reuse a DeepSeek provider from an OpenCode config for openJiuwen and DeepSeek. See the [Control README](packages/harnessdeck-control/README.md) for the API, dashboard tour, schedules/webhooks, and limits.

## Supported harnesses

| Harness | Connects through | Needs | Highlights |
|:--|:--|:--|:--|
| [`claude`](packages/harnessdeck/docs/harnesses/claude.md) | Claude Code via official `claude-agent-sdk` | `.[claude]` | Structured output, budgets, hooks, host tools, MCP |
| [`codex`](packages/harnessdeck/docs/harnesses/codex.md) | Codex CLI via `codex app-server` JSON-RPC | Codex CLI 0.180.0+ | Steering, dynamic host tools, MCP, structured output |
| [`deepseek`](packages/harnessdeck/docs/harnesses/deepseek.md) | DeepSeek's DSH runtime via pinned SDK preview | `.[deepseek]` + `DSH_HOME` | Native DSH sessions, MCP, approvals, user questions |
| [`openjiuwen`](packages/harnessdeck/docs/harnesses/openjiuwen.md) | openJiuwen `ReActAgent` via Python SDK | `.[openjiuwen]` | Steering, Agent Skills, host tools, MCP, structured output, SQLite checkpoints |
| [`openjiuwen-deep`](packages/harnessdeck/docs/harnesses/openjiuwen-deep.md) | openJiuwen `DeepAgent` via Python SDK | `.[openjiuwen]` | Autonomous DeepAgent runtime, workspace, host tools, MCP, structured output, checkpoints |
| [`openjiuwen-persistent`](packages/harnessdeck/docs/harnesses/openjiuwen-persistent.md) | openJiuwen `PersistentAgent` + SQLite host store | `.[openjiuwen]` | Long-lived sessions across requests/restarts, checkpoint/resume, delete session, host/MCP tools, approvals, ask-user, graceful abort, model selection, local skills, structured output, workspace read/write |
| [`acp`](packages/harnessdeck/docs/harnesses/acp.md) | Any ACP v1 agent over stdio JSON-RPC | An ACP agent command | OpenCode and Goose live-validated; ACP v2 is rejected loudly |

Install an extra with `pip install -e "packages/harnessdeck[name]"`. Codex and ACP use their own CLI/agent installation and native authentication. The `deepseek` adapter wraps DeepSeek's DSH runtime using the pinned `deepseek-harness-sdk==0.3.0rc2` and requires an explicit DSH home.

> [!IMPORTANT]
> HarnessDeck never fakes a capability. If an adapter does not advertise an operation, calling it fails with a typed error instead of degrading silently. This is what makes the same workflow predictable across runtimes.

## Capabilities at a glance

Every adapter streams normalized events. The matrix shows what each HarnessDeck adapter currently exposes and guarantees — not the full feature set of the underlying harness:

| Capability | `claude` | `codex` | `deepseek` | `openjiuwen` | `acp` |
|:--|:--:|:--:|:--:|:--:|:--:|
| Checkpoint & resume | ✅ | ✅ | ✅ | ✅ | ◐ |
| Delete session | ✅ | ✅ | — | ✅ | ◐ |
| Mid-turn steer | — | ✅ | — | ✅ | — |
| Graceful abort | ✅ | ✅ | — | ✅ | ✅ |
| Force abort | ✅ | ✅ | — | — | — |
| Host tools | ✅ | ✅ | — | ✅ | — |
| MCP servers | ✅ | ✅ | ✅ | ✅ | ✅ |
| Tool approvals | ✅ | ✅ | ✅ | ✅ | ✅ |
| User input | — | ✅ | ✅ | ✅ | ✅ |
| Model selection | ✅ | ✅ | — | ✅ | — |
| Structured output | ✅ | ✅ | — | ✅ | — |
| Budgets & hooks | ✅ | — | — | — | — |

**Legend:** ✅ supported · ◐ agent-dependent · — not advertised.

- **`deepseek`** — approvals and user questions apply to native DSH flows; the preview exposes no graceful/force abort, session delete, host tools, or model switching.
- **`acp`** — resume and delete depend on the session capabilities the agent negotiates; approvals and form elicitation are agent-initiated; tools and model choice stay with the agent.

Run `hd capabilities <harness>` for the full card, including optional host services and requirements.

## Stay in control

Agents can call your own Python tools through HarnessDeck (on Claude, Codex, and openJiuwen), and every adapter routes tool approvals through one host handler. Nothing runs until your approval handler says yes. Write the policy once — allow staging automatically, ask for production — and the same approval flow applies on every harness. If nobody answers, the call is denied. See [`examples/host/demo_host.py`](packages/harnessdeck/examples/host/demo_host.py) for a working approval, checkpoint, and resume flow.

<p align="center">
  <img src="packages/harnessdeck/docs/assets/approval-flow.svg" alt="The agent asks to run deploy(env=&quot;prod&quot;); HarnessDeck sends your app an approval request with the exact arguments; your app allows or denies (staging can auto-allow, production can ask). On allow, the tool runs and returns the result to the agent. On deny, nothing runs and the agent is told no. One approval handler for every harness, and no answer means no action." width="100%">
</p>

## Checkpoint. Close. Resume.

Export a checkpoint with `await session.export_checkpoint()`, close the session, then reopen the same native session in a new harness cycle with `Runtime.open(..., checkpoint=checkpoint, resume_policy="require")`. A failed resume fails loudly instead of silently starting fresh.

<p align="center">
  <img src="packages/harnessdeck/docs/assets/checkpoint-lifecycle.svg" alt="Cycle 1 opens a session, does work, saves a checkpoint, and ends. Cycle 2, after a restart, loads the checkpoint, resumes the same session, and keeps going. The checkpoint belongs to your app; the harness process does not have to stay alive." width="100%">
</p>

The same flow in a real run:

<p align="center">
  <img src="packages/harnessdeck/docs/assets/terminal.svg" alt="Real terminal transcript from the deepseek adapter: the agent stores COBALT-42, exports a checkpoint, resumes the same native session, and recalls COBALT-42." width="92%">
</p>

Recorded with `python packages/harnessdeck/examples/basics/checkpoint_resume.py --harness deepseek`: the second harness cycle resumes the same native session and recalls `COBALT-42`.

## Add skills once

A skill is a named set of instructions — usually a folder with `SKILL.md`. Pass it to `Runtime.open` and every harness gets it the same way:

```python
from harnessdeck import Runtime

runtime = Runtime()
async with await runtime.open(
    "codex",  # or "claude", "deepseek", "openjiuwen", "acp", "mock"
    workspace=".",
    skills=["skills/release-guide"],  # a folder with SKILL.md, or a direct SKILL.md
) as session:
    ...
```

You can also pass inline `Skill(name=..., description=..., instructions=...)` objects. HarnessDeck adds the skill text to the session instructions, so every harness sees it. Adapter-native skill features — Claude `config["skills"]`, Codex skill input items, and openJiuwen `config["skills"]` / `config["remote_skills"]` — remain available separately.

> Portable skills carry only the `SKILL.md` text. If a skill needs scripts or extra files, use a native skill or expose the action as a host tool or MCP server. HarnessDeck Control can attach skills and portable MCP server declarations to individual tasks.

## Two layers

HarnessDeck comes in two layers: Control is the optional team layer on top, and Core is the runtime library underneath.

| Layer | Package / CLI | What it is |
|---|---|---|
| **[HarnessDeck Control](packages/harnessdeck-control/README.md)** | `harnessdeck-control` · `hd-control` | Optional team layer: tasks, approvals, checkpoints, and automations. |
| **[HarnessDeck Core](packages/harnessdeck/README.md)** | `harnessdeck` · `hd` / `hdeck` | Runtime library: one Runtime API over every harness. Embed it in your app. |

Control uses Core's public API only; Core never imports Control. [Architecture](docs/architecture.md).

## Control: the team layer

HarnessDeck Control turns the runtime into a local control room. It runs on the same Core package and uses one SQLite database.

<p align="center">
  <img src="packages/harnessdeck-control/docs/assets/control-use-cases.svg" alt="What you can do with HarnessDeck Control: run a nightly review on a schedule, turn a webhook into an agent task, checkpoint long-running work and resume it later, and build your own console on the HTTP and Python API." width="100%">
</p>

- **Board tab:** shared task queue (priority, max attempts, optional skills and MCP), live run events pushed over SSE, approval inbox, cancel/allow/deny, checkpoint resume.
- **Automations tab:** fixed-interval schedules with run-now/pause/resume, plus webhook triggers at `/api/hooks/{id}`.
- **Runs on your accounts:** optional bearer token, OpenCode DeepSeek provider import for openJiuwen/DeepSeek, no credentials printed or logged.
- **Dashboard, HTTP API, Python API:** every dashboard action goes through the same HTTP API, and `ControlService` embeds the same queue and approvals in Python. See the [Control README](packages/harnessdeck-control/README.md) and [Control examples](packages/harnessdeck-control/examples/README.md).

```bash
# From packages/harnessdeck-control
python examples/quickstart.py
python examples/checkpoint_resume.py
python examples/approvals.py
python examples/automations.py
python examples/skills_mcp.py
python examples/dashboard_demo.py --reset
```

## Examples

Every Core example is harness-neutral: pass `--harness <name>`. Most scripts skip features the selected adapter does not advertise; the host demo requires an adapter with host tools and checkpoints.

| Area | What you will find |
|:--|:--|
| **Basics** | [`quickstart.py`](packages/harnessdeck/examples/basics/quickstart.py) · [`checkpoint_resume.py`](packages/harnessdeck/examples/basics/checkpoint_resume.py) · [`host_tools.py`](packages/harnessdeck/examples/basics/host_tools.py) · [`model_control.py`](packages/harnessdeck/examples/basics/model_control.py) |
| **Human in the loop** | [`approvals.py`](packages/harnessdeck/examples/interactions/approvals.py) · [`user_input.py`](packages/harnessdeck/examples/interactions/user_input.py) · [`turn_control.py`](packages/harnessdeck/examples/interactions/turn_control.py) |
| **MCP** | [`mcp_tools.py`](packages/harnessdeck/examples/mcp/mcp_tools.py) · [`mcp_add_server.py`](packages/harnessdeck/examples/mcp/mcp_add_server.py) |
| **End-to-end host** | [`examples/host/demo_host.py`](packages/harnessdeck/examples/host/demo_host.py) — deploy approval, checkpoint file, and resume across harness cycles |
| **Build an ACP agent** | [`examples/acp/minimal_agent.py`](packages/harnessdeck/examples/acp/minimal_agent.py) — a runnable ACP v1 server template |
| **Control examples** | [`examples/README.md`](packages/harnessdeck-control/examples/README.md) — service, approvals, checkpoints, automations, skills/MCP, dashboard demo, HTTP client |

```bash
python packages/harnessdeck/examples/host/demo_host.py --harness mock --reset
python packages/harnessdeck/examples/basics/checkpoint_resume.py --harness deepseek
python packages/harnessdeck/examples/interactions/turn_control.py --harness codex
python packages/harnessdeck/examples/mcp/mcp_tools.py --harness openjiuwen
```

See [Core examples README](packages/harnessdeck/examples/README.md) for every script, prerequisites, and adapter-specific notes.

## Documentation

| Guide | What you will find |
|:--|:--|
| [Two-layer architecture](docs/architecture.md) | Core vs Control responsibilities and dependency rules |
| [Core architecture](packages/harnessdeck/docs/architecture.md) | Core contract, lifecycle, event ordering, checkpoint rules, and design principles |
| [Writing a harness adapter](packages/harnessdeck/docs/harness-adapters.md) | Adapter protocols, discovery, enforcement, and the packaged conformance kit |
| [HarnessDeck Control](packages/harnessdeck-control/README.md) | Dashboard, HTTP API, approvals, schedules, webhooks, worker pool, examples, and limits |
| [Core examples](packages/harnessdeck/examples/README.md) | Runnable scripts, prerequisites, and harness-specific notes |
| [Live validation](packages/harnessdeck/docs/live-validation.md) | Step-by-step Claude and Codex live tests and result-bundle collection |
| [Minimal ACP agent](packages/harnessdeck/examples/acp/README.md) | A runnable ACP v1 server template and its extension points |
| [v0.1 plan](packages/harnessdeck/docs/plan.md) | Roadmap, validation record, and decisions |

**Harness guides:** [`claude`](packages/harnessdeck/docs/harnesses/claude.md) · [`codex`](packages/harnessdeck/docs/harnesses/codex.md) · [`deepseek`](packages/harnessdeck/docs/harnesses/deepseek.md) · [`openjiuwen`](packages/harnessdeck/docs/harnesses/openjiuwen.md) · [`openjiuwen-deep`](packages/harnessdeck/docs/harnesses/openjiuwen-deep.md) · [`openjiuwen-persistent`](packages/harnessdeck/docs/harnesses/openjiuwen-persistent.md) · [`acp`](packages/harnessdeck/docs/harnesses/acp.md)

## Project status

- **HarnessDeck Core** is **v0.1.0 pre-release** (alpha). Every adapter is covered by the deterministic offline suite and contract checks. The five core adapters have passed opt-in live tests: **Claude**, **Codex**, **DeepSeek**, **openJiuwen**, and **ACP with OpenCode 2.1.4 and Goose ACP 1.64.0**; the `openjiuwen-deep` and `openjiuwen-persistent` variants are covered by deterministic integration tests against a fake OpenAI-compatible server and have passed opt-in live validation (DeepAgent 3/3; PersistentAgent 8/8 including tools, approvals, ask_user, workspace, structured output, and abort). Live runs use each harness's native authentication.
- **HarnessDeck Control** is a **local v0.1.0 alpha MVP**: worker pool, priority/retry queue, approvals, SSE events, checkpoints, schedules/webhooks, per-task skills/MCP, optional shared token, OpenCode credential import, and a local dashboard. It has no TLS or multi-user accounts/RBAC yet — keep it bound to localhost.

Neither package is published to PyPI yet; install from a checkout. APIs may change before 1.0.

**Repository layout:** `packages/harnessdeck` (Core), `packages/harnessdeck-control` (Control), `docs/` (shared architecture doc), `scripts/` (repo checks), `.github/workflows/` (`core-ci.yml`, `control-ci.yml`).

## License

MIT © 2026 HarnessDeck contributors. See [LICENSE](LICENSE). Package-specific license files live in each package directory.

<p align="center">
  <sub>One control deck. Any harness. · <a href="#top">Back to top ↑</a></sub>
</p>
