# Flow log — 393-cmdk-readability

## fetch-bug / resume-detection / workspace (2026-12-04)

- BUG_ID: 393
- Issue: https://github.com/AlexanderMakarov/llm-wiki/issues/393
- Title: fix(ui): Cmd+K readability — demote source flood, Site session highlight, scannable rows
- Labels: bug, enhancement, self-heal
- State: OPEN; no existing PR
- SPEC_NAME: 393-cmdk-readability (fix-as-spec; soft link to completed 248-wiki-site-search-corpus for Wiki↔site match parity)
- BRANCH: fix/393-cmdk-readability
- WT: .claude/worktrees/fix-393-cmdk-readability
- TMP_VAULT: .worktree-vault
- MAIN: /home/i4ellendger/code/llm-wiki
- Next: diagnose

## diagnose (2026-12-04)

- Surfaces: llmwiki/render/js.py (LLMWIKI_MATCH, palette IIFE), css.py palette rules, build.py #palette shell
- (1) Source flood: wikiGroup uses searchMatch order; no kind:source demotion; Wiki-then-Site chrome. Reordering Wiki would break #248 MCP match parity.
- (2) Site highlight: siteResults drops lines; siteRowHtml marks title/meta only — docs/reference/ui.md ahead of code.
- (3) Dense rows: stacked type/title/meta + LINES_SHOWN=3 + padding.
- Tests/docs: tests/render/test_palette_match.py, docs/reference/ui.md; optional tests/e2e/test_search_palette.py
- Confidence: high
- Next: classify + operator choice on source-flood UX

## classify (2026-12-04)

- Verdict: mixed — Site body highlight = conformance to docs (and #248 presentation intent); source chrome + row density = presentation divergence / orphan polish
- SPEC_NAME: 393-cmdk-readability (fix-as-spec); no functional-spec.md to amend
- Related: 248-wiki-site-search-corpus (do not change match-order ACs)
- Next: await operator choice on source-flood approach, then fix

## decision (2026-12-04)

- Operator chose: mute `kind:source` Wiki rows (presentation only); Wiki match order unchanged (#248/MCP parity).

## fix + regression-test (2026-12-04)

- Files: llmwiki/render/js.py (siteResults keeps matchLines; siteRowHtml renders linesHtml; palette-row-source; result-head; LINES_SHOWN 3→2), llmwiki/render/css.py, docs/reference/ui.md, CHANGELOG.md, tests/render/test_palette_match.py (+7 tests, 4 fail on old js.py)
- Gates: ruff clean; tests/render 254 passed. Full suite/e2e not run locally (pytest_bdd missing; full run slow).

## verify-criteria (2026-12-04)

- Built demo vault to a scratch dir, drove palette in headless Chromium: queries python/session/claude → source rows muted (40/49/49), Site rows with body lines + `<mark>` (44/44, 95/95, 47/47), badge+title in `.result-head` on every row, 0 page errors.
- Issue criteria: Site rows highlight term ✔; source flood mitigated via muted rows, order unchanged ✔; docs/reference/ui.md updated ✔; before/after repro: before, Site rows had no body lines/marks.
- Next: smoke confirm → local review → commit-push. Link keyword: `Closes #393` (all owned criteria delivered; collapse/expand left to #390).

## local-review (2026-12-04)

- Verdict: Comment; 0 blockers, 3 nits (review.md is session-only, not committed).
- keep/drop: keep all. Applied: stage flow-log; test header "Four contracted behaviours" + blank line; fold duplicate `.result-meta` rule in css.py.
- Static gate: `ruff check` clean; `tests/render` 254 passed; full `tests/` (no e2e) passed before the nit edits.
- Separate bug found during smoke (dead `projects/<slug>.html` link for a wiki project page with no sessions): filed as #442, out of scope here.

## commit-push (2026-12-04)

- Link keyword: `Closes #393` — all issue-owned criteria delivered (repro before/after, Site highlight, source flood mitigated via muted rows with order unchanged, ui.md updated). Collapse/expand of long match lists is handed to #390 and does not count.
- Next: open PR, watch checks.
