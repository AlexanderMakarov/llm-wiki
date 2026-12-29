# Flow log — #468 weekly tokens per agent

- **Issue:** https://github.com/AlexanderMakarov/llm-wiki/issues/468
- **Branch:** `feat/468-weekly-tokens-per-agent`
- **WT:** `.claude/worktrees/feat-468-weekly-tokens-per-agent`
- **TMP_VAULT:** `.claude/worktrees/feat-468-weekly-tokens-per-agent/.worktree-vault`
- **MAIN:** `<main checkout>`

## fetch-ticket, resume-detection, workspace

Issue open, enhancement, no comments, no prior spec or PR. Worktree created from `origin/main` at `27d7aadd`; throwaway vault configured.

## specs — functional-spec

User accepted `functional-spec.md`. Decisions: stacked bars, not lines; one tooltip per week, not per segment.

## specs — technical-considerations

User accepted `technical-considerations.md`. Decisions: fixed chart color per agent, separate from badge colors; unlisted agents are gray; linear scale.

## specs — tasks

Wrote `tasks.md`: one implementation slice, one acceptance-test slice. Next: commit specs, then `/awos:implement`.

## implement

Both slices done. New module `llmwiki/viz_weekly_tokens.py`; shared week grid in `llmwiki/viz_heatmap.py`. Agent names come from the Tokens hint helper, so `cursor_ide` reads "Cursor Ide" in both places.

## verify

All acceptance criteria met. `ruff check` and the full `pytest` run pass; three new browser tests pass. A synthetic build at 1280px and 390px, light and dark, had all 61 weekly columns on heatmap columns and no page errors. Next: smoke confirm by the user, then local review.

## local-review

User confirmed the live smoke check. One independent review: Approve, 0 blockers, 3 nits; file `context/spec/468-weekly-tokens-per-agent/review.md` (session-only). Keep/drop: user kept all 3. Applied: one shared token-day parser, agent colors in the brand document, Activity docs split into bullets.

## commit-push

`ruff check`, the full `pytest` run, and the browser tests pass after the review fixes. PR keyword: `Closes #468`, because all three acceptance criteria are delivered and the rest is assigned to #470 and #459. Next: rebase, open the PR, wait for CI, ask for merge.
