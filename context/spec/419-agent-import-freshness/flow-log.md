# Flow log — 419-agent-import-freshness (#422)

## fetch-ticket
- Issue: https://github.com/AlexanderMakarov/llm-wiki/issues/422
- Labels: enhancement, self-heal (no bug → /implement-feature)
- State: OPEN; no existing PR or prior spec

## workspace
- BRANCH: feat/422-adapter-staleness
- WT: /home/i4ellendger/code/llm-wiki/.claude/worktrees/feat-422-adapter-staleness
- TMP_VAULT: $WT/.worktree-vault
- MAIN: /home/i4ellendger/code/llm-wiki
- Base: origin/main @ 1b507ea

## specs — /awos:spec
- Decisions: Home is the primary surface (nobody runs `sync --status`); last-import age is the headline signal; sources that load but yield no readable conversation become import errors (quarantine + Home Sync problem); filtered sessions are not a concern; no "quiet N days" alarm.
- Read-only live probe: 0 of ~3,800 in-lookback sources hit the unreadable branch today.
- functional-spec.md Approved (user: "update spec and implement").

## specs — /awos:tech + /awos:tasks
- technical-considerations.md: `sync.adapters` record written by convert_all; Home strip renders from the state sidecar at view time (diverges from the earlier "checked at build" answer — live ages, no foreign agents on demo/CI); pending count CLI-only.
- tasks.md: 4 slices. Next: commit specs, then implement.

## implement — /awos:implement
- One python-pro subagent ran Slices 1–4 sequentially (shared convert.py); all tasks.md items ticked; changes uncommitted on BRANCH.
- Deviations: dropped `llmwiki/sync/__init__.py` re-exports (import cycle convert→sync.lookback→sync.status); `unknown` verdict when pending count fails; shared `convert.discover_lookback_refs`; Home strip tests extend tests/test_home_problems_banner.py; new heal_kb entry `sync.unreadable_source`; R6 "parsed 0 records" warning now only for filter-emptied sources.

## verify
- `ruff check llmwiki tests scripts` clean; `pytest tests/ -q` exit 0 (orchestrator re-run).
- Read-only live probe: `sync --status --vault <live>` renders Agent imports table in 1.8 s, no paths (all `never` until a new-code sync).
- Agent smoke on TMP_VAULT: codex_cli-only sync → strip "codex_cli · imported 2m ago" via Playwright.
- Next: local-review (smoke confirm by user first).

## local-review — smoke round 1 → rework (Slice 5)
- User feedback on the TMP_VAULT preview: put freshness in the Pipeline state table's first column instead of a strip; split Cursor into IDE vs CLI; store-level ("unknown") errors must reach Home.
- Rework by the same subagent: strip removed; `sync.adapters[*].label` via `agent_label.adapter_label`; table second line (imported / stale · lag / error: can't read store); `detect_agent_label` checks exact adapter tags before model; Cursor IDE / Cursor CLI labels; `convert_all` catches per-adapter listing errors, records `error`, continues; `sync_failure` lists them; `sync --status` shows ERROR.
- Note: Home rows split Cursor only after the next `synth` / `synth --estimate` (build reuses stored rows).
- Next: smoke round 2, then independent review.

## local-review — smoke round 2 (live vault, run by orchestrator at user's request)
- Live sync/status/estimate/build with worktree code: 0 errors; Cursor rows split; Cursor CLI read "never imported" (no record yet), Cursor IDE had no line (adapter not enabled in live config).
- Fix (orchestrator, small): first record seeds `last_import` from the adapter's newest `sync.files` stamp (`history_import`); Home never shows "never imported" on a row; a row whose agent this vault's sync does not process reads `not synced here`. Tests added in tests/test_force_counters.py + tests/test_home_problems_banner.py; docs/spec/CHANGELOG updated.
- Re-run on live: Cursor CLI "imported 4 hours ago", Cursor IDE "not synced here", others "imported 50 minutes ago".
- Next: user smoke confirm, then independent review.
- User asked for precise wording instead of "not synced here": a full sync now records `skipped` (`disabled` / `no_store`) per agent adapter it did not run (`adapters.settings.skipped_sync_adapters`); Home reads `import turned off in config` / `store not found on this machine`, else `no sync record yet`. Tests + docs updated.
- Live re-run: Cursor IDE "imported 61 days ago · import turned off in config"; others imported 12 min – 5 h ago; 0 errors.

## local-review — independent review
- Smoke confirmed by user ("lgtm") on the live Home table.
- Reviewer (fixed prompt, strongest tier): Verdict Comment — 0 Blockers, 4 Nits.
- Review file: context/spec/419-agent-import-freshness/review.md (session-only, gitignored)
- keep/drop: pending user answer.
- keep/drop (user): N1 → document as intended behaviour; keep N2, N3, N4. Applied in Slice 6 (see tasks.md). Clean full suite before fixes: rc=0 (an earlier red run was the isolation guard tripping on a concurrent flow-log write).

## commit-push
- Static gate: `ruff check llmwiki tests scripts` clean; `pytest tests/ -q` rc=0 after review fixes.
- PR link keyword: `Closes #422` — the issue's asks (per-adapter freshness in CLI status + site home, stale/ok with lag, no private paths, ok after `sync --adapter`) are all delivered; extras (unreadable-as-error, store-listing errors, Cursor IDE/CLI split) came from the operator during smoke.
- Final committed log state; later stages report in chat only.
