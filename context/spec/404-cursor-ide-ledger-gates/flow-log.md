# Flow log — #404 cursor IDE ledger gates

## fetch-bug
- BUG_ID: 404
- Title: fix: Cursor IDE usage ledger ignores cursor_ide enabled flag and lookback
- URL: https://github.com/AlexanderMakarov/llm-wiki/issues/404
- Labels: bug, self-heal
- Symptom: `cursor_usage_ledger` upserts `cursor_ide` token rows ignoring adapter enabled=false and lookback/`since`; dry-run discards ledger status; no repair path for prior ledger rows
- Linked: #396 (PR #399), #402
- Next: resume-detection → workspace

## resume-detection
- Issue OPEN; no merged/open PR for #404
- Owning feature notes: `context/spec/396-cursor-usage-ledger/` (spike only, no functional-spec)
- SPEC_NAME: `404-cursor-ide-ledger-gates` (orphan fix-as-spec)
- Next: workspace

## workspace
- BRANCH: fix/404-cursor-ide-ledger-gates
- WT: .claude/worktrees/fix-404-cursor-ide-ledger-gates
- TMP_VAULT: .claude/worktrees/fix-404-cursor-ide-ledger-gates/.worktree-vault
- MAIN: /home/i4ellendger/code/llm-wiki
- Next: diagnose

## diagnose
- Repro: synthetic vault — undated + pre-since ledger rows both upserted as cursor_ide; apply takes no config
- Root cause: apply_ledger_totals_to_raw_sessions lacks enabled/since gates; _last_activity_from_ledger_row falls back to now(); migrate discards ledger lines and skips apply on dry_run; no purge for cursor-usage-ledger: fingerprints
- Next: classify

## classify
- Verdict: orphan / no functional-spec to amend (396 spike-notes only)
- Closest related: lookback (#192) / cursor_ide ingest (#176) — ledger bypasses adapter gates
- Amend-spec: skip
- Next: fix

## fix
- Gate: new `ledger_gate(config)` → `(active, since)`; inactive when `cursor_usage_ledger` off or `adapters.cursor_ide.enabled: false`; `since` = `resolve_effective_since(None, config, "cursor_ide")`
- `sync_cursor_usage_ledger` returns `skipped (cursor_ide adapter disabled)` and does not scan
- `apply_ledger_totals_to_raw_sessions(vault, config, *, dry_run)` — config now required positional; skips rows outside lookback; undated rows (no raw `ended`/`started`/`date`, no header ms) skipped; raw mtime no longer a date source
- New `purge_ledger_rows(vault, config, *, dry_run)` → `(raw_stripped, sessions_removed)`: drops `cursor-usage-ledger:` stubs not re-derivable now, plus `cursor_ide` stubs whose totals equal a rejected cache bucket (raw-seed overwrote fingerprint); strips raw `token_totals` equal to rejected bucket
- `migrate session-tokens`: collects ledger status lines, runs purge (always, before raw seed) then apply (dry-run too); report keys `ledger_status`, `ledger_upserts`, `ledger_raw_patched`, `ledger_removed`, `ledger_raw_stripped`; `print_report` shows them; coverage `since` for `cursor_ide`
- `convert.py` sync passes config to apply (no purge on sync)
- Files: llmwiki/cursor_usage_ledger.py, llmwiki/migrate_session_tokens.py, llmwiki/convert.py, tests/test_cursor_usage_ledger.py (signature only), CHANGELOG.md (#396 bullet amended), docs/UPGRADING.md, docs/configuration-reference.md, docs/reference/cli.md
- Verified: ruff clean; `pytest -k "ledger or session_tokens or token or cursor"` green; smoke on TMP_VAULT (disabled / pre-since / undated rows removed, in-window kept, raw strip)
- Next: test (regression tests by testing-expert)

## regression-test
- File: `tests/test_cursor_usage_ledger_gates.py` (new; `# @layer: integration`, `# @spec: 404-cursor-ide-ledger-gates`, 11 `@regression` cases); existing `tests/test_cursor_usage_ledger.py` unchanged beyond the fix's signature update
- Covers: `ledger_gate` disabled/since; apply no-op when cursor_ide disabled; sync skip line + no cache write; pre-lookback rows skipped; undated rows skipped (no lookback); raw `started` qualifies undated header; purge strips out-of-window ledger stubs (prefix + totals-match) and raw `token_totals`; purge drops undated rows; purge with cursor_ide disabled; purge `dry_run` byte-identical; `run_migration --dry-run` reports `ledger_status`/`ledger_upserts`/`ledger_raw_patched`/`ledger_removed` and writes nothing; disabled dry-run reports skip + zero; coverage `since_by_agent` includes `cursor_ide`
- Hermetic: `LLMWIKI_CURSOR_TOKEN_EVENTS` → tmp, `global_vscdb_path` patched, `_volatile` reset; migrate via `adapters=[]`, `skip_raw=True`; coverage via `REGISTRY={}`
- Result: 20 passed (14 new + 6 existing), ruff clean
- RED: 10 single-line mutations in a /tmp copy (gate ignores disabled, sync skip removed, lookback ignored, undated treated current, raw date ignored, purge dry-run writes, purge prefix rule removed, raw strip removed, migrate ledger report zeroed, coverage cli-only) — every mutation fails ≥1 test
- Next: verify / PR

## verify-criteria
- AC1 disabled apply: (0,0) — pass
- AC2 lookback: only in-window NEW upserted; OLD/UND skipped — pass (see TMP_VAULT smoke)
- AC3 purge removes out-of-window fingerprint + strips raw totals; disabled purge clears remaining — pass
- AC4 migrate dry-run reports ledger_upserts/status; bytes identical — pass
- pytest test_cursor_usage_ledger_gates.py + test_cursor_usage_ledger.py: 20 passed
- Next: smoke confirm (user)

## verify-criteria / smoke
- User authorized agent-run live smoke
- PRE: cursor_ide 326/535 measured/known, all 326 ledger fingerprints, ~167M sum
- dry-run: ledger skipped (disabled), upserts 0, removed 326, stripped 326
- apply: same; POST measured 0, ledger_fingerprints 0, known still 535 (aggregate known floor)
- build: ran against live vault from WT
- Next: local-review

## local-review
- Verdict: request changes (1 blocker, 3 nits); user kept ALL findings
- B1 applied: `purge_ledger_rows` drops a `cursor-usage-ledger:` stub only when the gate is inactive or the lookback rejects that cache row; stubs absent from an empty/partial scan survive
- N1 applied: `sync_cursor_usage_ledger` validates via `ledger_gate`; invalid lookback yields `cursor usage ledger: skipped (invalid cursor_ide lookback: …)`
- N2 applied: apply/purge take optional `by_conv`; `dry_run_ledger_rows` feeds the in-memory rescan to migrate `--dry-run` (None when the real run would keep the on-disk cache)
- N3: review.md is session-only — do not stage; stage tests + this context folder at commit
- Tests added: `test_purge_keeps_in_window_ledger_rows_missing_from_cache[empty|partial]`, `test_sync_reports_invalid_cursor_ide_lookback`, `test_migrate_dry_run_counts_come_from_the_rescan_not_the_saved_cache`; dry-run migrate test DB now holds both composers
- RED: all 4 new cases fail with the three fixes reverted; GREEN: gates + ledger files 24 passed; `-k "ledger or session_tokens or cursor_usage or migrate"` 128 passed; ruff clean
- Next: commit / PR

## commit-push
- Issue link keyword for PR: Closes #404 — all four expected items delivered (gates, lookback/undated, purge repair, dry-run ledger reporting) plus review B1/N1/N2
- Static gate: ruff clean; pytest tests/ exit 0
- keep/drop: keep all; applied
- Next: remote-gates (stop appending flow-log after PR opens)
