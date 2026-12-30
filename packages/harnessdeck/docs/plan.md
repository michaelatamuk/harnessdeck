# HarnessDeck - v0.1 Plan

- **Status:** v0.1.0 pre-release shipped 2026-12-26; active plan continues with post-alpha items below
- **Repository:** <https://github.com/michaelatamuk/harnessdeck> (public)
- **Workspace layout:** monorepo — Core at `packages/harnessdeck` (dist `harnessdeck`), Control at `packages/harnessdeck-control` (dist `harnessdeck-control`)
- **Previous detailed discovery plan:** [plan-2026-12-26.md](plan-2026-12-26.md) — archived, superseded by this page

This page is the actionable roadmap. It lists what blocks a credible `v0.1`
alpha, what comes next, and what is intentionally deferred. The archived plan
keeps the original 810-line discovery checklist for history only; do not treat
its unchecked boxes as the current backlog.

## Where the project is now

| Area | State |
|---|---|
| Core contract and runtime | **Done.** `Runtime`, `RuntimeSession`, normalized events, tools, MCP specs, portable skills, approvals, user input, checkpoints, capability negotiation, 28-check conformance kit. |
| Harness adapters | **Done and deterministic-tested:** `claude`, `codex`, `deepseek`, `openjiuwen`, `acp` (plus the built-in `mock` test harness). |
| Live validation | **Passed for all five adapters:** Claude (5/5), Codex (6/6), DeepSeek Harness (DSH), openJiuwen, and ACP via OpenCode `2.1.4` and Goose ACP `1.64.0`. See the validation record below. |
| openJiuwen structured output | **Done.** `config["output_schema"]` mounts the reserved `structured_output` tool + finish rail; validated and captured as `TurnResult.structured_output`; tested on openJiuwen `0.1.19` and `0.1.23.post1`. |
| End-to-end host demo | **Done.** `examples/host/demo_host.py`: host-owned deploy approval, checkpoint file, and resume in a new cycle. Covered by a mock integration test and a live openJiuwen/DeepSeek run. |
| Packaging | **Done:** MIT `LICENSE`, PEP 621 metadata, project URLs, sdist/wheel build and `twine check`; clean-wheel Core→Control install smoke in `scripts/check_wheels.py` (CI). **Not on PyPI by decision.** |
| CI | **Green** on GitHub Actions: lint (`ruff`, `mypy`), 6-cell test matrix (Ubuntu/Windows × Python 3.11–3.13), and openJiuwen job (Ubuntu/Windows, Python 3.13). Verified through validation commit `4d3baf2` (run `52000259825`). Local full offline suite: **822 passed, 7 skipped** on both openJiuwen `0.1.23.post1` and `0.1.19` (2026-12-26). |
| Public README | **Done.** Compact hero, plain-language Why section with three single-idea visuals (five-integration contrast, what HarnessDeck handles vs what the harness keeps, native streams converging into one shared stream), fit/not-fit as text, "Stay in control" approval flow, checkpoint lifecycle, capability matrix, quick start, examples, and honest status. |
| Live-validation handoff | **Used successfully.** [live-validation.md](live-validation.md) + `scripts/live_validate.py --harness all` produced a passing bundle on macOS arm64 (Claude 5/5, Codex 6/6; validation commit `ddda299`, Claude fork test fixed in `4d3baf2`). |

## v0.1 exit criteria

- [x] MIT license, package metadata, wheel/sdist build, and `twine check`.
- [x] Public GitHub repository and CI workflow committed.
- [x] openJiuwen structured output wired, documented, and tested on both supported openJiuwen lines.
- [x] Deterministic CLI demos and a runnable ACP minimal-agent example.
- [x] End-to-end host demo (`examples/host/demo_host.py`), tested with mock and live with openJiuwen/DeepSeek.
- [x] A second ACP v1 agent live-validated beyond OpenCode: Goose ACP `1.64.0` (plain turn + checkpoint resume).
- [x] **Claude live validation** passed: 5/5 tests with native Claude Code login.
- [x] **Codex live validation** passed: 6/6 tests with native Codex ChatGPT login.
- [x] **CI green** on GitHub Actions (see CI row above and the repository badge).
- [x] Version tag `v0.1.0` and GitHub pre-release with release notes.

## Validation record (v0.1.0)

Claude and Codex were validated by running
`python scripts/live_validate.py --harness all` on macOS arm64 (Python 3.12.2)
on top of commit `ddda299` with native logins. The Claude fork-step test fix
landed in `4d3baf2`; the result bundle (`validation-results/20261226-195225/`)
is gitignored and was not committed.

| Adapter | Live result | Environment / auth |
|---|---|---|
| Claude | **5 passed, 0 failed, 0 skipped** | macOS arm64, Python 3.12.2, `claude-agent-sdk` 0.2.205, native Claude Code login; harmless `CanUseToolShadowedWarning` in the non-approval test |
| Codex | **6 passed, 0 failed, 0 skipped** | macOS arm64, Python 3.12.2, Codex CLI 0.180.0, native Codex ChatGPT login |
| DeepSeek | Live checkpoint demo passed (2 live tests previously passed) | DSH runtime preview via pinned `deepseek-harness-sdk==0.3.0rc2`, DeepSeek Messages API |
| openJiuwen | Live tests and host demo passed | DeepSeek V4 Flash endpoint; adapter tested on openJiuwen `0.1.19` and `0.1.23.post1` |
| ACP | 2/2 live tests passed per agent | OpenCode `2.1.4` and Goose ACP `1.64.0` on Windows |

## Pre-alpha blockers

**None.** All v0.1 exit criteria are met. The package remains a GitHub
pre-release and is intentionally **not published to PyPI** yet. Re-run
[live-validation.md](live-validation.md) after any change to the Claude or Codex
transport or adapter live path.

## Post-alpha (P1)

- **PyPI publication decision.** Deliberately deferred. If/when approved: render README for PyPI (relative SVG paths do not load there), verify package installation from a clean environment, and publish `0.1.x`.
- **More native adapters.** Add only on demand and only after an adapter meets the definition of done below. Do not add adapters just to lengthen the hero list.
- **Host API ergonomics.** Per-turn structured-output options, typed event filters, sync convenience wrappers if demanded, and improved CLI inspection commands.
- **Operations and scale** (only as demand appears): HTTP/JSON-RPC daemon, TypeScript client, observability hooks, durable queueing, hosted/multi-tenant patterns.
- **Budget controls** where a native harness exposes them; openJiuwen budgets remain unimplemented.

## Deferred / out of scope for v0.1

- Being an agent framework, model gateway, or model provider.
- Migrating native sessions between vendors or emulating absent vendor capabilities.
- Hosted multi-tenant service, dashboards, billing, or team management.
- Centralized credential storage or HarnessDeck-owned login flows.
- Team/workflow orchestration and multi-agent planning features.
- Automatic installation/authentication of vendor CLIs and SDKs.
- Supporting ACP v2 preview before the protocol stabilizes.

## Decisions locked

| Date | Decision |
|---|---|
| 2026-12-26 | License: **MIT**. |
| 2026-12-26 | Public repository: **`michaelatamuk/harnessdeck`**. |
| 2026-12-26 | **Do not publish to PyPI yet**; install from checkout. |
| 2026-12-26 | README lists five adapters (four native + generic ACP); `mock` is presented as a test harness, not a product harness. |
| 2026-12-26 | Hero uses brand names (Claude Code, Codex, DeepSeek, openJiuwen) plus “and more”; no side illustration. |
| 2026-12-26 | README visuals use one idea per image, plain wording (no jargon), large labels, and sparse text. Visuals show the five-integration contrast, what HarnessDeck handles vs what the harness keeps, native streams converging into one shared event stream, the host approval flow, and the checkpoint/resume lifecycle. Fit/not-fit is plain text, not a picture; text-only lists don't earn an image. |
| 2026-12-26 | openJiuwen structured output uses openJiuwen's native pattern: reserved `structured_output` tool + finish rail. |
| 2026-12-27 | Portable skills: `Skill` + `Runtime.open(skills=[...])` accepts inline skills or `SKILL.md` paths and composes their text into session instructions for every adapter. Native skill mechanisms remain adapter-specific; portable skills carry no neighboring files. |
| 2026-12-27 | Monorepo reorg: HarnessDeck project = HarnessDeck Core (`packages/harnessdeck`, dist `harnessdeck`, CLI `hd`) + HarnessDeck Control (`packages/harnessdeck-control`, dist `harnessdeck-control`, CLI `hd-control`, local alpha MVP with SQLite priority/retry queue + worker pool, cancellation, per-task portable skills/MCP servers, approval inbox, checkpoint resume, SSE live events, fixed-interval schedules and webhook triggers, cost/token totals, optional shared bearer auth, OpenCode credential import, examples, HTTP API, and Board/Automations dashboard). Core never imports Control; Control uses only Core's public top-level API; CI builds a Core wheel before testing Control. |

## Definition of done for an adapter

- Advertises only capabilities it actually implements; unsupported calls fail loudly.
- Deterministic offline tests and the packaged conformance suite pass.
- Opt-in live tests exist and have passed for at least one real runtime; failures are classified safely and secrets never appear in events, checkpoints, or logs.
- Adapter guide documents setup, config, capabilities, limits, and live-test requirements.
- README matrix/harness table and architecture diagram are updated.
- No vendor code is vendored into `src`; vendor SDKs stay lazy and optional.

## How to update this plan

- Check items off with a date and commit note; add newly discovered blockers under pre-alpha.
- Keep this page short. Put speculative ideas in the archived plan or GitHub issues, not here.
