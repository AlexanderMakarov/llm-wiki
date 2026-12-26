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

Wrote `tasks.md` with four slices (hint, heatmap, docs, QA). Tests not skipped. QA agent: `testing-expert`. Implementation agents: `python-pro`, docs `generalPurpose`. Next: commit specs, then `/awos:implement`.
