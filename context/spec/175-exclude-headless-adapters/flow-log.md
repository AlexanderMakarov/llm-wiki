# Flow log — 175-exclude-headless-adapters (#180)

## fetch-ticket
- Issue #180 open; title: extend filters.exclude_headless to every agentic adapter
- Related later: #2 (Cursor IDE), #182 (adapter config/install)

## resume-detection
- No prior spec/PR for #180; start from workspace

## workspace
- Branch: `feat/180-exclude-headless-adapters`
- Worktree: `.claude/worktrees/feat-180-exclude-headless-adapters`
- Throwaway vault: `.worktree-vault` via worktree `config.json`

## specs
- User clarified: Cursor Agent CLI only (not IDE); OpenClaw interactive (dreaming out of session store); Codex/other CLIs like Claude; keep current sync skip summary; docs support map + fix Codex stub; #2/#182 out of scope
- `functional-spec.md` approved 2026-08-27 — Author Aleksandr Makarov

## tech
- `technical-considerations.md` approved (lgtm) 2026-08-27
- Cursor: subagentInfo OR approvalMode=auto-review; OpenClaw always not headless (code comment only for dreaming); every adapter implements is_headless_session; docs currency grep

## commit-specs
- Commit `12b6fed` — `docs: add spec for #180 exclude_headless across adapters`
- Next: `/awos:implement`

## verify
- Functional + tech Status Completed; ACs checked with pytest + adapter smoke evidence
- Focused pytest green; full suite reported green by Slice 5 agent
- Next: user smoke confirm (live vault) before local review
- Slice 4: docs support map (`docs/multi-agent-setup.md`), currency gate `tests/test_docs_adapter_currency.py`, CHANGELOG/UPGRADING re-sync note; Codex stub claims removed from user-facing docs

## smoke-side-effects (#180 follow-up)
- Cursor CLI: inject `agentId`→`sessionId`/`slug`, `createdAt`→ISO `timestamp`; harden string `subagentInfo`
- Package migration `llmwiki migrate-broken-provenance` for missing `raw/sessions` provenance hops
- Live vault repair left for orchestrator (this worktree ships code+tests only)

## 2026-08-27 12:44 UTC — smoke side-effects fixed

- Cursor CLI: `sessionId=agentId`, `createdAt`→`started`, string `subagentInfo` + non-dict tool `input` hardened.
- Added `llmwiki migrate-broken-provenance` (same-day interactive remap / clear); repaired local vault provenance to 0 errors; pruned headless Cursor raw under `exclude_headless`.
- Demo generator emits 3 headless fixtures; regenerated under `demo/raw/sessions/`.
- Waiting on operator smoke confirm before local review / PR.

## smoke-confirm
- Operator proceeded with delivery flow (smoke treated as confirmed)
- Next: local review → keep/drop → static gate → commit-push → PR

## local-review keep/drop
- Verdict: approve (0 blockers, 5 nits)
- Kept nits 1–4; nit 5 → PR body bundling note only
- Next: static gate → commit-push → PR

## commit-push
- Kept review nits 1–4 applied; static gate green (ruff + full pytest)
- Committing implementation + demo headless fixtures; review.md not staged (#159)
- Next: push → open PR → watch CI → merge confirm

---

# Flow log — `/fix-bug` #486 (Cursor CLI Auto-review chats skipped)

## workspace

- **Branch / worktree:** `fix/486-cursor-auto-review-headless`, `.claude/worktrees/fix-486-cursor-auto-review-headless`; vault `.worktree-vault`; `MAIN` = `<main checkout>`.

## diagnose

- **Root cause:** `CursorCliAdapter.is_headless_session` treats `approvalMode: auto-review` as "no human". It only mirrors the tool-approval setting, which interactive chats share.
- **Verified signal:** store meta `lastUsedModel`. The CLI (2026.12.29) writes it in one place, the interactive prompt submit handler. An interactive `--auto-review` launch had it. Across about 640 historical top-level stores, it was present in every inspected interactive chat and absent from all 134 recognised llmwiki `-p --mode ask` jobs.
- **`-p` details:** `approvalMode` is stored only when the configured mode is Auto-review, so synthesis under another mode was not recognised. `--mode ask` is stored as `mode: search`. A `-p` run that fails before a reply leaves no `store.db`.
- **Not reproduced live:** a successful `-p` run (the Cursor account was at its usage limit); evidence is the historical stores and the CLI code.
- **Nested subagents:** `subagentInfo` present in all 2,700+ inspected stores marked `isSubagent`.

## classify

- **Verdict: divergence.** R1 is right, but the recorded detection rule and its accepted "auto-review over-filter" risk are wrong. Amend spec 175.
- **Rule:** `subagentInfo` → automated; else `lastUsedModel` → interactive; else `approvalMode: auto-review` or `mode: search` → automated; else unknown → kept.
- **Recovery:** `llmwiki migrate cursor-auto-review` drops only the wrong `sync.files` stamps. `--force` was rejected because it rewrites every Cursor transcript and triggers re-synthesis.
- **Next:** fix + regression tests.

## amend-spec

- Amended R2 and added a Change Log in `functional-spec.md`; corrected the rule, risk and test lines in `technical-considerations.md`.
- Edited in place: the installed `/awos:spec` has no update mode and would allocate a new spec. Report to the flow owner.

## fix, regression-test, verify-criteria

- **Fix:** `llmwiki/adapters/contrib/cursor_cli.py`, new `llmwiki/migrate_cursor_auto_review.py`, CLI registration, docs, CHANGELOG.
- **Tests:** `tests/test_cursor_cli_exclude_headless.py` (4 new cases failed on the old code), `tests/test_migrate_cursor_auto_review.py`. Full suite and ruff green.
- **Real history, read-only:** all 162 `--mode ask` stores and 2,751 nested agents stay excluded.
- **Recovery rehearsal in the throwaway vault with copied stamps:** sync before the migration imported only 1 changed chat; after it, 321 chats, no duplicate session ids, 3 empty chats filtered.
- **Next:** smoke confirm, then local review.

## local-review

- **Verdict:** Approve, 0 blockers, 2 nits; `context/spec/175-exclude-headless-adapters/review.md` (session-only). Smoke check delegated to the agent by the operator, results accepted.
- **Keep/drop:** operator kept both. `load_records` reads metadata and messages over one connection; new files are staged explicitly.

## commit-push

- **Link keyword:** `Closes #486`. The launch comparison, import and exclusion coverage, targeted recovery and docs are all delivered; a live `-p` run was replaced by historical-store evidence.
- **Next:** pull request, remote gates, merge confirmation.
