# HarnessDeck - v0.1 Plan

- **Status:** active roadmap, re-baselined 2026-12-26
- **Repository:** <https://github.com/michaelatamuk/harnessdeck> (public)
- **Previous detailed discovery plan:** [plan-2026-12-26.md](plan-2026-12-26.md) — archived, superseded by this page

This page is the actionable roadmap. It lists what blocks a credible `v0.1`
alpha, what comes next, and what is intentionally deferred. The archived plan
keeps the original 810-line discovery checklist for history only; do not treat
its unchecked boxes as the current backlog.

## Where the project is now

| Area | State |
|---|---|
| Core contract and runtime | **Done.** `Runtime`, `RuntimeSession`, normalized events, tools, MCP specs, approvals, user input, checkpoints, capability negotiation, 28-check conformance kit. |
| Harness adapters | **Done and deterministic-tested:** `claude`, `codex`, `deepseek`, `openjiuwen`, `acp` (plus the built-in `mock` test harness). |
| Live validation | **Passed:** openJiuwen, DeepSeek Harness (DSH), and ACP via OpenCode `2.1.4` and Goose ACP `1.64.0`. **Pending:** Claude and Codex native-auth live turns. |
| openJiuwen structured output | **Done.** `config["output_schema"]` mounts the reserved `structured_output` tool + finish rail; validated and captured as `TurnResult.structured_output`; tested on openJiuwen `0.1.19` and `0.1.23.post1`. |
| End-to-end host demo | **Done.** `examples/host/demo_host.py`: host-owned deploy approval, checkpoint file, and resume in a new cycle. Covered by a mock integration test and a live openJiuwen/DeepSeek run. |
| Packaging | **Done:** MIT `LICENSE`, PEP 621 metadata, project URLs, sdist/wheel build and `twine check`. **Not on PyPI by decision.** |
| CI | **Green** on GitHub Actions run `51982597966` for commit `8878a96`: lint, 6-cell test matrix (Ubuntu/Windows × Python 3.11–3.13), and openJiuwen job (Ubuntu/Windows, Python 3.13). Local full offline suite: **822 passed, 7 skipped** on both openJiuwen `0.1.23.post1` and `0.1.19` (2026-12-26). |
| Public README | **Done.** Compact hero, three single-idea Why visuals (realistic second-harness scenario, three-part architecture, four principles), capability matrix, quick start, examples, and honest status. |
| Live-validation handoff | **Ready for another machine.** [live-validation.md](live-validation.md) + `scripts/live_validate.py` run the opt-in Claude/Codex suites and produce a redacted `validation-results/<timestamp>/` bundle (`report.txt`, `summary.json`, logs). |

## v0.1 exit criteria

- [x] MIT license, package metadata, wheel/sdist build, and `twine check`.
- [x] Public GitHub repository and CI workflow committed.
- [x] openJiuwen structured output wired, documented, and tested on both supported openJiuwen lines.
- [x] Deterministic CLI demos and a runnable ACP minimal-agent example.
- [x] End-to-end host demo (`examples/host/demo_host.py`), tested with mock and live with openJiuwen/DeepSeek.
- [x] A second ACP v1 agent live-validated beyond OpenCode: Goose ACP `1.64.0` (plain turn + checkpoint resume).
- [ ] **Claude live turn + checkpoint/resume** pass with valid native credentials.
- [ ] **Codex live turn + checkpoint/resume** pass with valid native credentials.
- [x] **CI green** on run `51982597966` (commit `8878a96`; docs-only commits after that do not change code).
- [ ] Version tag `v0.1.0` and GitHub release notes (after Claude and Codex live validation).

## Pre-alpha blockers (must finish before announcing v0.1)

CI stabilization is complete (run `51982597966`). The remaining blockers are the
two native-auth live validations and the release cut. The validation machine
should follow [live-validation.md](live-validation.md) and run
`python scripts/live_validate.py --harness all`; send back the resulting
`validation-results/<timestamp>/` bundle.

1. **Claude live validation.** Authenticate Claude Code (native login or `ANTHROPIC_API_KEY`) and run the opt-in live suite: plain streamed turn, checkpoint/resume, and at least one host-tool or approval path. Fix anything the real SDK exposes; keep failures classified safely.
2. **Codex live validation.** Run `codex login` or configure an API key, then run the opt-in live suite: plain turn, steer/abort smoke, checkpoint/resume, and structured output. Fix anything the real `codex app-server` exposes.
3. **Release cut.** Update README project status if needed, tag `v0.1.0`, publish GitHub release notes, and verify the repository README renders correctly (badges, diagrams).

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
| 2026-12-26 | README visuals use one idea per image with large labels and sparse text. The problem visual shows a realistic first-to-second harness story, not a team integrating all five at once. |
| 2026-12-26 | openJiuwen structured output uses openJiuwen's native pattern: reserved `structured_output` tool + finish rail. |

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
