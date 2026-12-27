# Scripts

## `live_validate.py`

Runs the opt-in live suites for Claude and/or Codex and writes a redacted,
shareable result bundle. It never reads, writes, or prints credential values
beyond redacting common key patterns from test output.

```bash
python scripts/live_validate.py --dry-run
python scripts/live_validate.py --harness claude
python scripts/live_validate.py --harness codex
python scripts/live_validate.py --harness all
```

Results go to `validation-results/<UTC timestamp>/` (gitignored) with
`report.txt`, `summary.json`, and one `<harness>.log` per suite. Full
instructions and result-sharing guidance are in
[`docs/live-validation.md`](../docs/live-validation.md).
