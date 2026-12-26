<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
    <img src="docs/assets/banner-light.svg" alt="HarnessDeck — One Python API. Every agent harness." width="100%">
  </picture>
</p>

<p align="center">
  <strong>The control plane for agent harnesses.</strong><br>
  <sub>One contract for sessions, streaming, tools, MCP, approvals, and checkpoints — across six adapters.</sub>
</p>

<p align="center">
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#how-it-works"><img src="https://img.shields.io/badge/core_dependencies-0-22C55E?style=flat-square" alt="Core dependencies: none"></a>
  <a href="#supported-harnesses"><img src="https://img.shields.io/badge/harnesses-6-4F46E5?style=flat-square" alt="Harnesses: 6"></a>
  <a href="#why-harnessdeck"><img src="https://img.shields.io/badge/conformance-28_checks-0891B2?style=flat-square" alt="Conformance checks: 28"></a>
  <a href="#project-status"><img src="https://img.shields.io/badge/status-alpha-F59E0B?style=flat-square" alt="Status: alpha"></a>
</p>

<p align="center">
  <a href="#why-harnessdeck">Why HarnessDeck?</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#supported-harnesses">Harnesses</a> ·
  <a href="#capabilities-at-a-glance">Capabilities</a> ·
  <a href="#examples">Examples</a> ·
  <a href="#documentation">Docs</a>
</p>

HarnessDeck is an independent Python library and CLI for driving many agent harnesses through one API. It standardizes everything around the agent loop — sessions, ordered event streams, host tools, MCP servers, approvals, user questions, checkpoints, and cancellation — while each harness keeps its own native models, tools, and authentication. It is not an agent framework or a model gateway: it is the layer between your application and the runtime that does the work.

**A good fit for:** multi-harness chat UIs · agent evaluation and benchmarking · coding-agent routers · IDE and desktop integrations · automated remediation and CI.

## Why HarnessDeck?

- **One API, any harness.** Change `"codex"` to `"claude"`, `"openjiuwen"`, `"deepseek"`, `"acp"`, or `"mock"` without changing your session, event, interaction, or checkpoint code.
- **Capabilities are explicit.** Every adapter publishes what it supports. Calling anything else raises `UnsupportedCapabilityError` — no hidden fallbacks, no silent degradation.
- **Native harnesses stay native.** HarnessDeck wraps the real SDK, CLI, or protocol. Claude Code, Codex, DeepSeek Harness, openJiuwen, and ACP agents keep their own credentials, models, and tool ecosystems.
- **Human control is part of the contract.** Stream output, queue follow-ups, steer active turns, pause, abort, approve tool calls, answer user questions, and resume later — wherever the adapter supports it.
- **Testable offline from day one.** A deterministic mock harness, fake vendor runtimes, and 28 conformance checks let you develop and test without credentials or network.

## How it works

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Diagram: your app calls HarnessDeck through Runtime and RuntimeSession; HarnessDeck normalizes streaming events, tools and MCP, approvals and input, and checkpoints across six adapters: mock, openjiuwen, claude, codex, deepseek, and acp." width="100%">
</p>

## Quick start

From a repository checkout with Python 3.11+:

```bash
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e .            # add ".[openjiuwen]", ".[claude]", or ".[deepseek]" when needed
```

Run your first harness — no credentials required:

```bash
hd harnesses
hd run --harness mock "hello harness"
```

```text
Echo: hello harness
```

Or use the same harness from Python:

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("mock", workspace=".") as session:
        result = await session.run("hello harness")
        print(result.final_text)  # Echo: hello harness


asyncio.run(main())
```

`hd run --harness mock --json "hello harness"` emits newline-delimited JSON events. Use `hd capabilities` to inspect every adapter; `hdeck` and `python -m harnessdeck` are aliases for `hd`.

> [!TIP]
> Start with `mock`, then change the harness name. Adapter-specific setup lives in `config={...}` and stays out of your application logic.

## Supported harnesses

| Harness | Connects through | Needs | Highlights |
|:--|:--|:--|:--|
| [`mock`](docs/harnesses/mock.md) | Deterministic in-memory runtime | Built in | Zero-credential tests, demos, and contract reference |
| [`openjiuwen`](docs/harnesses/openjiuwen.md) | openJiuwen `ReActAgent` via Python SDK | `.[openjiuwen]` | Steering, Agent Skills, host tools, MCP, SQLite checkpoints |
| [`claude`](docs/harnesses/claude.md) | Claude Code via official `claude-agent-sdk` | `.[claude]` | Structured output, budgets, hooks, host tools, MCP |
| [`codex`](docs/harnesses/codex.md) | Codex CLI via `codex app-server` JSON-RPC | Codex CLI 0.180.0+ | Steering, dynamic host tools, MCP, structured output |
| [`deepseek`](docs/harnesses/deepseek.md) | DeepSeek Harness via pinned SDK preview | `.[deepseek]` + `DSH_HOME` | Native DSH sessions, MCP, approvals, user questions |
| [`acp`](docs/harnesses/acp.md) | Any ACP v1 agent over stdio JSON-RPC | An ACP agent command | OpenCode and the ACP ecosystem; ACP v2 is rejected loudly |

Install an extra with `pip install -e ".[name]"`. Codex and ACP use their own CLI/agent installation and native authentication. The `deepseek` adapter is pinned to `deepseek-harness-sdk==0.3.0rc2` and requires an explicit DSH home.

> [!IMPORTANT]
> HarnessDeck never fakes a capability. If an adapter does not advertise an operation, calling it fails with a typed error instead of degrading silently. This is what makes the same workflow predictable across runtimes.

## Capabilities at a glance

Every adapter streams normalized events. Everything else is declared explicitly:

| Capability | `mock` | `openjiuwen` | `claude` | `codex` | `deepseek` | `acp` |
|:--|:--:|:--:|:--:|:--:|:--:|:--:|
| Checkpoint & resume | ✅ | ✅ | ✅ | ✅ | ✅ | ◐ |
| Delete session | ✅ | ✅ | ✅ | ✅ | — | ◐ |
| Mid-turn steer | ✅ | ✅ | — | ✅ | — | — |
| Graceful abort | ✅ | ✅ | ✅ | ✅ | — | ✅ |
| Force abort | ✅ | — | ✅ | ✅ | — | — |
| Pause / resume | ✅ | — | — | — | — | — |
| Host tools | ✅ | ✅ | ✅ | ✅ | — | — |
| MCP servers | — | ✅ | ✅ | ✅ | ✅ | ✅ |
| Tool approvals | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| User input | ✅ | ✅ | — | ✅ | ✅ | ✅ |
| Model selection | ✅ | ✅ | ✅ | ✅ | — | — |
| Structured output | — | — | ✅ | ✅ | — | — |
| Budgets & hooks | — | — | ✅ | — | — | — |

**Legend:** ✅ supported · ◐ agent-dependent · — not advertised.

- **`acp`** — resume and delete depend on the session capabilities the agent negotiates; approvals and form elicitation are agent-initiated; tools and model choice stay with the agent.
- **`deepseek`** — approvals and user questions apply to native DSH flows; the preview exposes no graceful/force abort, session delete, host tools, or model switching.
- **`mock`** — checkpoints live in memory and persist for the adapter instance.

Run `hd capabilities <harness>` for the full card, including optional host services and requirements.

## Checkpoint. Close. Resume.

Export an opaque checkpoint at a turn boundary, then reopen the same native session in a new harness cycle. With `resume_policy="require"`, a failed resume stays loud instead of silently starting fresh.

<p align="center">
  <img src="docs/assets/terminal.svg" alt="Terminal transcript: the mock harness stores 'cobalt', exports a checkpoint, resumes the same native session, recalls 'cobalt', and deletes the session." width="92%">
</p>

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("mock", workspace=".") as first:
        await first.run("remember cobalt")
        checkpoint = await first.export_checkpoint()

    async with await runtime.open(
        "mock", checkpoint=checkpoint, resume_policy="require"
    ) as resumed:
        result = await resumed.run("recall")
        print(result.final_text)  # Memory: cobalt


asyncio.run(main())
```

Want to see it in your terminal? Run `python examples/basics/checkpoint_resume.py --harness mock`.

## Examples

Every example is harness-neutral: it defaults to `mock`, accepts `--harness <name>`, and skips features the selected adapter does not advertise.

| Area | What you will find |
|:--|:--|
| **Basics** | `quickstart.py` · `checkpoint_resume.py` · `host_tools.py` · `model_control.py` |
| **Human in the loop** | `approvals.py` · `user_input.py` · `turn_control.py` |
| **MCP** | `mcp_tools.py` · `mcp_add_server.py` |
| **Build an ACP agent** | [`examples/acp/minimal_agent.py`](examples/acp/minimal_agent.py) — a runnable ACP v1 server template |

```bash
python examples/basics/quickstart.py --harness mock
python examples/interactions/turn_control.py --harness mock
python examples/mcp/mcp_tools.py --harness openjiuwen
```

See [examples/README.md](examples/README.md) for every script, prerequisites, and adapter-specific notes.

## Documentation

| Guide | What you will find |
|:--|:--|
| [Architecture](docs/architecture.md) | Core contract, lifecycle, event ordering, checkpoint rules, and design principles |
| [Writing a harness adapter](docs/harness-adapters.md) | Adapter protocols, discovery, enforcement, and the packaged conformance kit |
| [Examples](examples/README.md) | Runnable scripts, prerequisites, and harness-specific notes |
| [Minimal ACP agent](examples/acp/README.md) | A runnable ACP v1 server template and its extension points |

**Harness guides:** [`mock`](docs/harnesses/mock.md) · [`openjiuwen`](docs/harnesses/openjiuwen.md) · [`claude`](docs/harnesses/claude.md) · [`codex`](docs/harnesses/codex.md) · [`deepseek`](docs/harnesses/deepseek.md) · [`acp`](docs/harnesses/acp.md)

## Project status

HarnessDeck is **v0.1 alpha** and not yet published to PyPI. Every adapter is covered by the deterministic offline suite and contract checks; opt-in live tests have passed for **openJiuwen**, **DeepSeek Harness**, and **ACP with OpenCode 2.1.4**. Claude and Codex need their native credentials for live model turns. APIs may change before 1.0.

<p align="center">
  <sub>One control deck. Any harness. · <a href="#top">Back to top ↑</a></sub>
</p>
