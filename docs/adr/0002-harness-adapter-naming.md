# ADR 0002: Harness adapter naming

- **Status:** accepted
- **Date:** 2026-12-26
- **Product:** HarnessDeck (`C:\workspace\openjiuwen-trc\harnessdeck`)

## Context

The scaffold originally called backend integrations "drivers" and stored them
under `src/harnessdeck/drivers/` with a `driver.py` file per backend. A survey
of comparable products showed that the agent-harness ecosystem uses different
vocabulary:

- **Vercel AI SDK Harnesses** calls the integration packages **harness
  adapters** (`@ai-sdk/harness-claude-code`, `@ai-sdk/harness-codex`,
  `@ai-sdk/harness-acp`) and explicitly separates **harnesses** from
  **model providers**.
- **VS Code** calls Claude, Codex, and Copilot backends **agent harnesses**.
- **Coder** describes its ACP integration as an **adapter** that launches a
  **harness** inside the workspace.
- **LangChain / LlamaIndex / LiteLLM** use **integrations** or **providers**
  for model-layer integrations.
- **"Driver"** is established in database and infrastructure ecosystems
  (ODBC/JDBC/SQLAlchemy drivers, Docker storage drivers), not in agent-harness
  SDKs.

## Decision

Use harness-centric vocabulary throughout HarnessDeck:

- A **harness** is the complete agent runtime being operated (Claude Code,
  Codex, openJiuwen, DeepSeek Harness, ...).
- A **harness adapter** is the package that connects one harness to the
  HarnessDeck contract. Adapters live under
  `src/harnessdeck/harnesses/<name>/adapter.py`.
- Public types: `HarnessAdapter`, `HarnessInfo`, `HarnessRegistry`,
  `HarnessNotFoundError`, `HarnessTurnError`.
- CLI: `hd harnesses`, `hd capabilities [harness]`, `hd run --harness <name>`.
- Runtime API: `Runtime.harnesses()`, `Runtime.open(harness=...)`.
- Entry-point group: `harnessdeck.harnesses`.
- Checkpoint identity fields: `harness`, `harness_version`,
  `native_session_id`.
- Raw passthrough payload: `RawEvent(harness=..., name=..., data=...)`.
- Reserve **provider** for model providers (`model_provider`, OpenAI,
  Anthropic, ...). It is not a synonym for harness adapter.

## Consequences

- Directories, API names, CLI commands, docs, and tests share one vocabulary.
- Existing "driver" names from the scaffold are removed; because the project is
  pre-release there is no compatibility alias.
- The openJiuwen adapter's large module remains under
  `harnesses/openjiuwen/adapter.py` for now and should be split by
  responsibility (`config.py`, `mapping.py`, `mcp.py`, `runtime.py`) without
  changing the public package path.
