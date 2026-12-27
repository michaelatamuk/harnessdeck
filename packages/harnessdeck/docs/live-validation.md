# Live validation: Claude and Codex

HarnessDeck's offline suite uses deterministic fake runtimes for Claude and Codex.
This guide is for validating those two adapters against the real runtimes on a
machine with valid credentials, then sending the result bundle back.

**The validation machine needs network access and its own native credentials.**
Do not copy API keys into the repository, this guide, or any result file.

> **First validation round complete (2026-12-26):** on macOS arm64, Claude passed
> **5/5** and Codex passed **6/6** using native logins. See the validation record
> in [plan.md](plan.md). Keep this guide for re-validation after live-path changes.

## Fast path

With Python 3.11–3.13:

```powershell
# Windows PowerShell (see POSIX equivalents below)
git clone https://github.com/michaelatamuk/harnessdeck.git
cd harnessdeck\packages\harnessdeck
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,claude]"
```

If PowerShell blocks `Activate.ps1`, skip activation and run
`.\.venv\Scripts\python.exe` in place of `python` for the commands below.

`.[claude]` installs `claude-agent-sdk`; Codex needs no Python extra, only the
external Codex CLI. Authenticate both harnesses natively first (details below),
then run:

```powershell
python scripts/live_validate.py --dry-run
python scripts/live_validate.py --harness all
```

The helper sets the `HARNESSDECK_*_LIVE` gates automatically, runs both live
suites, prints the output, and writes a result bundle to
`validation-results/<UTC timestamp>/`:

- `report.txt` — overall pass/fail, commit, counts, and environment summary
- `summary.json` — machine-readable version of the same
- `claude.log` — verbose pytest output for Claude
- `codex.log` — verbose pytest output for Codex

**Send back that whole folder as a zip.** `validation-results/` is gitignored.

> The helper never asks for, reads, or stores credentials. It records only
> whether auth-related environment variables are present and redacts common key
> and Bearer-token patterns from captured output. Still review the logs before
> sharing and never paste a key into an issue or chat.

For POSIX shells, activate with `source .venv/bin/activate`; the same commands
work otherwise.

## Claude live validation

### Install and authenticate

```powershell
python -m pip install -e ".[claude]"    # claude-agent-sdk>=0.2.205,<0.3
```

The SDK bundles the Claude Code CLI. Use **one** of these auth methods:

1. **Existing Claude Code login/credentials** on this machine (default). No
   HarnessDeck API-key setting is needed.
2. **API key in the environment** for this terminal session only:

   ```powershell
   $env:ANTHROPIC_API_KEY = "sk-ant-..."   # do not write this into a file
   # POSIX: export ANTHROPIC_API_KEY="sk-ant-..."
   ```

Optional environment variables:

| Variable | Meaning |
|---|---|
| `CLAUDE_LIVE_MODEL` | Model id passed to the live tests. If unset, Claude uses its default. Set this if your account only has access to specific models. |
| `CLAUDE_CONFIG_DIR` | Optional path inherited by the bundled Claude CLI if your credentials live in an isolated config directory. Leave unset for the normal `~/.claude` login. |

The live tests use `setting_sources=[]` and a temporary workspace, so project or
user Claude settings files are not loaded into the test sessions.

### Run Claude only

```powershell
python scripts/live_validate.py --harness claude
# or manually (the helper sets the gate automatically):
$env:HARNESSDECK_CLAUDE_LIVE = "1"
python -m pytest -p no:logging -v --tb=short `
  tests/integration/claude/test_claude_live.py `
  tests/integration/claude/test_claude_live_controls.py
```

Expected result: **5 passed, 0 failed, 0 skipped**.

| File | Tests | What is validated |
|---|---|---|
| `test_claude_live.py` | 2 | Plain streamed turn, portable `HostTool` (`add`), follow-up turn, session export/delete, checkpoint resume with history recall, session fork |
| `test_claude_live_controls.py` | 3 | Graceful and force abort followed by a successful turn; host approval allow path; host approval deny path fails closed |

Common Claude issues:

- **401/403/authentication error** — the key or Claude Code login is invalid or
  lacks model access. Re-authenticate, or set `CLAUDE_LIVE_MODEL` to a model your
  account can use.
- **All tests skipped** — `claude-agent-sdk` is not installed in the active
  environment, or the manual command ran without the gate variable. Use the
  helper or reinstall the extra.
- **Timeout** — the helper default is 1200 seconds per harness; pass
  `--timeout-seconds 1800`. Keep the log even if a test times out.

## Codex live validation

### Install, update, and authenticate

Codex needs the external Codex CLI, version **0.180.0 or newer**. The adapter
speaks `codex app-server --listen stdio://` JSON-RPC directly, so no Python extra
is needed.

```powershell
codex --version
# Expected: codex-cli 0.180.0 or newer
codex login status
# Expected: logged in (ChatGPT login or API-key configuration)
```

If `codex` is not on `PATH`:

```powershell
$env:HARNESSDECK_CODEX_BIN = "C:\Users\you\AppData\Roaming\npm\codex.cmd"
```

Authenticate Codex using its own native flow (`codex login`, or an API key
configured in Codex's `CODEX_HOME`). HarnessDeck does not own or store Codex
credentials.

Optional environment variables:

| Variable | Meaning |
|---|---|
| `HARNESSDECK_CODEX_BIN` | Explicit Codex executable path; useful when it is not on `PATH` or multiple versions are installed. |
| `HARNESSDECK_CODEX_LIVE_HOME` | Isolated `CODEX_HOME` for the tests. It must already contain valid Codex auth if you set it; leave unset to use the normal home. |
| `HARNESSDECK_CODEX_LIVE_MODEL` | Model id to pass to the tests. If unset, Codex uses its default; model discovery/selection still uses the live `model/list` catalog. |

The live tests use a temporary workspace, a read-only sandbox, and no OS-level
approval prompts; host-tool approval is exercised by the adapter itself.

### Run Codex only

```powershell
python scripts/live_validate.py --harness codex
# or manually:
$env:HARNESSDECK_CODEX_LIVE = "1"
python -m pytest -p no:logging -v --tb=short `
  tests/integration/codex/test_codex_live.py `
  tests/integration/codex/test_codex_live_controls.py
```

Expected result: **6 passed, 0 failed, 0 skipped**.

| File | Tests | What is validated |
|---|---|---|
| `test_codex_live.py` | 3 | Plain turn and metadata/usage, checkpoint resume with history recall and session delete, live model discovery + selection |
| `test_codex_live_controls.py` | 3 | Portable `HostTool` with approval allow and deny/fail-closed, graceful abort recovery, force abort + process recovery |

Common Codex issues:

- **CLI not found / version unsupported** — install Codex CLI 0.180.0 or newer,
  or set `HARNESSDECK_CODEX_BIN`. The adapter reads the version from
  `initialize` and rejects older versions with `codex_version_unsupported`.
- **401/auth error** — run `codex login` on this machine. If
  `HARNESSDECK_CODEX_LIVE_HOME` is set, that isolated home needs its own login
  or API-key config.
- **Model discovery fails** — the active account/plan may not expose a usable
  `model/list` catalog. Set `HARNESSDECK_CODEX_LIVE_MODEL` to a known model and
  include the log; model discovery itself may still be reported as a failure.
- **Rate limit / timeout / abort timing** — rerun once with the helper default
  timeout; capture the log even on failure. Graceful abort may finish before the
  interrupt arrives, which the test accepts; force abort must end `ABORTED`.

## What to send back

Preferred: the whole `validation-results/<timestamp>/` directory zipped, produced
by `scripts/live_validate.py --harness all` on the latest `main`:

```text
validation-results/
  20261226-123456/
    report.txt
    summary.json
    claude.log
    codex.log
```

Acceptance for this validation round:

- Claude: `5 passed, 0 failed, 0 skipped`
- Codex: `6 passed, 0 failed, 0 skipped`
- Helper: overall `passed`, both suites `exit_code=0`, commit matches current
  `main` (the helper records `git_commit`; a dirty checkout is recorded as a
  warning).

If you run the manual pytest commands instead, save each command's complete
output plus a short environment file (Python version, OS, `git rev-parse HEAD`,
`codex --version`, `python -m pip show claude-agent-sdk`) under
`validation-results/manual/`. Do not include environment values for keys.

Failure bundles are still useful: send the bundle and a one-line note with the
model/provider used and whether auth was a login or an API key. Never include the
key itself.

## Cleanup and notes

- Do not commit `validation-results/`; it is gitignored on purpose.
- The helper does not install anything, start a browser login, or change auth.
- After a successful run, pull the latest `main` before running again; the test
  files are versioned with the adapter.
