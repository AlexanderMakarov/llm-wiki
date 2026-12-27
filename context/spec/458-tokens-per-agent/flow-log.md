# Flow log — #458 tokens per agent

- **Issue:** https://github.com/AlexanderMakarov/llm-wiki/issues/458
- **Branch:** `feat/458-tokens-per-agent`
- **WT:** `.claude/worktrees/feat-458-tokens-per-agent`
- **TMP_VAULT:** `.claude/worktrees/feat-458-tokens-per-agent/.worktree-vault`
- **MAIN:** `<main checkout>`

## fetch-ticket

Normalized GitHub issue #458 (enhancement). No comments. Linked umbrella #322 remains open; this ticket owns per-agent counts/shares and the Activity heatmap. No existing spec or PR.

## resume-detection

Issue open. No prior spec, flow-log, or merged PR. Start at workspace, then specs.

## workspace

Created worktree from `origin/main`. Throwaway vault configured. Baseline `python3 -m pytest tests/ -q` passed.

## specs — functional-spec

Wrote `functional-spec.md`. User accepted. Status: Approved. Decisions:

- Day heatmap tooltip: combined day total only; no per-agent split.
- Day rule for this ticket: existing last-activity UTC day; caption + `docs/reference/ui.md`.
- Follow-up #459 for exact spend timestamps, or even lifetime spread, with migration assumed.

## specs — technical-considerations

User accepted. Status: Approved.

## specs — tasks

Wrote `tasks.md` with four slices (hint, heatmap, docs, QA). Tests not skipped. QA agent: `testing-expert`. Implementation agents: `python-pro`, docs `generalPurpose`.

## commit-specs

Committed `docs: add spec for #458 tokens per agent` on `feat/458-tokens-per-agent` (`93f230b4`). Not pushed.

## implement

All four slices in `tasks.md` are `[x]`. Hint amounts/shares, matching sidecar refresh, Agents Tokens heatmap, heatmap units, docs, and changelog are in the working tree. Tests: `tests/test_viz_tokens.py`, `tests/test_session_tokens_wiring.py`, `tests/test_viz_heatmap.py`, `tests/test_build_analytics.py`. Product files remain uncommitted.

## verify

Verified 11/11 functional-spec acceptance criteria on the throwaway vault. Status: Completed. Evidence: Home/Analytics hint after refresh (`- Claude Code: 4.1B tokens (82%), 1/1 sessions`, `- Codex CLI: 900.0M tokens (18%), 1/1 sessions`, throughput line kept); usage `by_agent` sums equal headline `5000000000`; Agents Tokens after Agents Activity; omitted on the no-token vault; hover `Agents Tokens 2026-03-01 — 4.1B tokens`; units `session`/`tokens`/`calls`/`reads`; totals `5.0B tokens · busiest 2026-03-01: 4.1B`; caption and `docs/reference/ui.md` last-activity rule. Screenshots (gitignored): `tests/e2e/screenshots/458-tokens-per-agent-home-hint.png`, `...-analytics-hint.png`, `...-analytics-heatmap.png`, `...-analytics-no-tokens.png`. `ruff check llmwiki tests scripts` passed. `python3 -m pytest tests/ -q` passed. Roadmap has no #458 item. Product context unchanged. Next: smoke confirm, then local review.

## smoke feedback

User asked to rename Agents Activity to Agents Sessions and to explain the last-activity UTC day rule in the Last 7 days avg hint. Applied both, including the project-page heatmap, and updated the spec to 13 criteria. Verified in the browser on Home, Analytics, and the project page. Screenshots (gitignored): `tests/e2e/screenshots/458-tokens-per-agent-index-pace-hint.png`, `...-analytics-pace-hint.png`. Ruff and the affected test modules passed. Next: smoke confirm, then local review.

## local-review

User confirmed smoke. Review file (gitignored): `context/spec/458-tokens-per-agent/review.md`. Verdict: Comment. 0 blockers, 4 nits. Keep/drop: user kept all 4 nits; all applied. Static gate: `ruff check llmwiki tests scripts` and `python3 -m pytest tests/ -q` passed.

## commit-push

Commit `feat(analytics): show tokens per agent and add a tokens heatmap (#458)` on `feat/458-tokens-per-agent`. Issue link: `Closes #458`, because every acceptance criterion the issue owns is delivered. Next: open the PR and wait for CI.
