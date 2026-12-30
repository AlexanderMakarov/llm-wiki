# Flow log — #472 Claude Code token streaming dedup

## fetch-bug
- BUG_ID: 472
- Title: bug: Claude Code token totals count streaming duplicates
- URL: https://github.com/AlexanderMakarov/llm-wiki/issues/472
- Labels: bug, docs, important, planned
- Symptom: `compute_token_totals` sums usage on every assistant JSONL line; one streamed API call spans several lines
- Next: resume-detection → workspace

## resume-detection
- Issue OPEN; no PR. Older `#472` commits on `main` are upstream's numbering, not this issue
- SPEC_NAME: `472-claude-token-stream-dedup` (orphan fix-as-spec)
- Next: workspace

## workspace
- BRANCH: fix/472-claude-token-stream-dedup
- WT: .claude/worktrees/fix-472-claude-token-stream-dedup
- TMP_VAULT: .claude/worktrees/fix-472-claude-token-stream-dedup/.worktree-vault
- MAIN: <main checkout>
- Next: diagnose

## diagnose
- Repro: identical usage on lines sharing one `requestId` is summed. On local Claude Code JSONL (counts only): 58,887 usage lines, 23,591 API calls, 2.16x inflation; non-zero usage never differs inside a group
- Root cause: `compute_token_totals` (`llmwiki/convert.py`) has no per-call grouping
- `migrate session-tokens` would not fully correct a vault: (a) `upsert_session_tokens` skips on an unchanged origin fingerprint even when totals differ; (b) subagent transcripts share the parent's `sessionId`, so only the first raw page per id is patched; (c) patching raw bumps mtime, which makes `synth` redo the page
- Next: classify

## classify
- Verdict: conformance; orphan, no functional-spec to amend
- In scope: dedup plus (a), (b), (c), all needed for "stored sessions are corrected"
- Out of scope (pre-existing): one store key per `sessionId`, so subagent tokens are not added to the aggregates; ids repeated across resumed files; sessions whose origin file is gone
- Next: fix

## fix
- `compute_token_totals` counts one usage per `requestId`, else `message.id`, else per record; the largest copy wins
- `upsert_session_tokens` skips only when fingerprint and totals are both unchanged
- `migrate session-tokens`: keeps raw mtime; matches each subagent page to its own transcript; ambiguous matches are left unpatched; main transcript wins the shared store row; `--dry-run` uses the same in-memory upserts, so its counts match apply
- Docs: `docs/adapters/claude-code.md`, `docs/UPGRADING.md`, `docs/reference/cli.md`, `CHANGELOG.md`
- Next: regression-test

## verify-criteria
- Sample: 40 real Claude sessions with subagents, 108 raw pages, copied to scratch vaults; checked with an independent counter
- Before: 6/108 pages right. Old `migrate`: 6/108. New `migrate`: 108/108 pages and all 36 store rows right; page sum 430.0M → 205.3M
- `--dry-run` wrote nothing and matched apply (102 patched, 104 upserts); raw mtimes unchanged; second apply patched 0
- Full-size apply takes several minutes: the closing coverage pass re-reads every origin (pre-existing)
- Full-size copy (stopped by the check's own time limit before the store was saved): all 482 corrected Claude pages kept their mtime. Cursor ledger fills of pages without totals still bump mtime (pre-existing, `cursor_usage_ledger.py`); docs wording scoped to Claude Code pages

## regression-test
- Added to `tests/test_converter_metrics.py`, `tests/test_session_tokens_usage.py`, `tests/test_session_tokens_wiring.py`; 7 cases fail on `origin/main` and pass here
- Next: smoke confirm → local-review
- Live vault, at the operator's request, with a verified backup and the operator's adapter settings: 482 Claude pages corrected (5.97B → 2.93B tokens), Claude store total 12.22B → 8.08B; no other page content or mtime changed; `synth --estimate` shows 0 sources to redo
- 3 pages rose: sessions resumed after the page was written; new totals match the transcripts
- `--adapter claude_code` alone let the raw seed put older page values into 10 Codex rows (same on `main`); repaired with `--adapter codex_cli --skip-raw`. The documented unrestricted command re-reads Codex
- Full suite rerun: green
- The Codex repair pass overwrote 71 correct Codex pages: 75 Codex session ids are shared by several transcripts and the last one read wins (same on `main`). Restored from the backup; the live vault now differs from it only in the 482 Claude page totals
- Scope addition: migrate leaves a page alone when several main transcripts share its session id, because the upgrade note sends users to this command. No main Claude transcripts share an id
- Rehearsal of the guarded migrate on copies of the pre-migration backup: 482 Claude pages change, 0 Codex/Cursor/OpenClaw pages change, all mtimes kept. Full suite green with the guard
- Smoke confirm: operator accepted the results
- Next: local-review

## local-review
- Verdict: Approve, 0 blockers, 4 nits. Keep/drop: operator kept all four
- Applied: parent page keeps the stored row when its transcript is gone (also in the raw seed, where a later subagent page could overwrite it); ambiguous rows stay `in_raw`; dry-run comment narrowed; ambiguous pages counted in the report
- Next: static gate → commit-push

## local-review (second pass, requested by the operator)
- Verdict: Approve, 0 blockers, 2 nits. Keep/drop: operator kept both, then asked for a third pass
- Applied: the parent page keeps the row only when it has totals and a row exists; extra main pages of one session are counted as ambiguous
- Third pass: Approve, 0 blockers, 2 nits; operator kept both and asked for a fourth pass. Applied: with no main transcript the parent page always supplies the stored row, also under `--skip-raw`; the upgrade note names ambiguous pages
- Splitting the suite into four parallel parts fails 5 adapter-registry tests, the same 5 on `origin/main` (order dependency, pre-existing); the serial suite is the gate

## commit-push
- Issue link keyword: `Closes #472`; every acceptance criterion is delivered
- Fourth local-review pass: Approve, 0 blockers, 0 nits. keep/drop: n/a (0 findings)
- Static gate: ruff clean, full serial suite green
- After merge: the operator's live vault needs one more migrate, because scheduled syncs on `main` still write inflated totals
