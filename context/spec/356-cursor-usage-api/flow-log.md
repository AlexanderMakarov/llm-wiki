# Flow log — #356 Cursor usage API (ACP/AO Tokens)

- **Issue:** https://github.com/AlexanderMakarov/llm-wiki/issues/356
- **Branch:** `feat/356-cursor-usage-api`
- **Delivered:** `cursor_usage_api` config (`off` | `dashboard` | `admin`), `llmwiki/cursor_usage_api.py`, sync/migrate integration, hook-wins dedupe, tests in `tests/test_cursor_usage_api.py`, docs + CHANGELOG.

## Follow-up — backfill to the sync lookback (2026-11-05)

- **Gap found live:** the first poll only fetched the last 3 days and later polls started at `high_water_ms`, so ACP sessions older than the first poll never got Tokens (most of a month of ACP runs uncovered on the operator vault). Dashboard retention was verified read-only to reach back several months.
- **Change:** `backfill_floor_ms()` resolves the `cursor_cli` lookback (`adapters.cursor_cli.since` → `filters.since`; none set = all retained history, invalid date = poll skipped with a status line). `backfilled_from_ms` in `cursor-usage-api-state.json` triggers one `[floor, now]` fetch when missing (first poll / caches from the 3-day build) or when the lookback moves earlier; otherwise polling stays incremental. Failed fetches leave the marker unset so the backfill retries.
- **Tests:** `tests/test_cursor_usage_api.py` — first-poll floor, legacy cache re-fetch, incremental after backfill, earlier-lookback re-backfill, retry after 429.
- **Still out of scope:** #396 IDE ledger semantics (ignores `cursor_ide.enabled` / lookback) — separate fix.

## Follow-up — sync stalls on large API caches (2026-12-08)

- **Symptom:** `llmwiki sync` sat silent at full CPU for many minutes after the last adapter line when the API cache held thousands of conversations.
- **Cause:** `apply_api_totals_to_raw_sessions` ran per cached conversation, and each iteration parsed and rewrote `usage/session-tokens.json` and re-read the whole Cursor hook-event log twice (hook check, then again via the ledger check). Quadratic in cache size.
- **Change:** `conversation_ids_with_hook_usage()` and `conversation_ids_with_ledger_usage(vault)` read each source once and share the per-row rule with the per-id checks, so hook-wins dedupe is unchanged (empty `conversation_id` still falls back to `conversationId`, as in `load_events`). The upsert loop runs inside `session_tokens_batch(vault)`: one load, one aggregate rebuild, one write; it joins an outer batch on the `migrate` path.
- **Tests:** `tests/test_cursor_usage_api.py::test_apply_api_totals_reads_and_writes_shared_files_once` — one `session-tokens.json` write, one hook-log read, only API-only conversations upserted. RED on the old code (40 writes).
- **Next likely slow step (out of scope):** `refresh_token_coverage_known` re-parses every `cursor_cli`, `claude_code` and `codex_cli` transcript on each sync with no lookback.
