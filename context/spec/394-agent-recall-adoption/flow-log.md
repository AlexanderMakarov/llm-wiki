# Flow log — #394 Agent recall adoption

- **Issue:** https://github.com/AlexanderMakarov/llm-wiki/issues/394
- **Branch:** `feat/394-agent-recall-adoption`
- **WT:** `.claude/worktrees/feat-394-agent-recall-adoption`
- **TMP_VAULT:** `.claude/worktrees/feat-394-agent-recall-adoption/.worktree-vault`
- **MAIN:** `<main checkout>`

## fetch-ticket / resume-detection

Issue open, enhancement, no comments. No prior spec, branch, or PR. Linked #390 and #392 are open and not blockers.

## workspace

Worktree created from `origin/main` with a throwaway vault.

## specs

Baseline measured read-only (aggregates only):

- Non-repo interactive sessions: 13% recall-shaped; of those, 10% searched the wiki. `llmwiki-query` was never invoked.
- Live MCP telemetry, `wiki_search` with zero hits: 1 word 35%, 2 words 58%, 3+ words 56%.
- Vault pages (sources, entities, concepts): 94% sources, 6% entities and concepts. No syntheses.
- In Claude Code the MCP tools can be deferred: the agent sees tool names only, not descriptions, so the skill description carries the trigger.
- Memex reference: `nicosuave/memex`, `skills/memex-search/SKILL.md`.

User accepted `functional-spec.md`. Decisions:

- Published numbers are percentages only, no raw counts from a real machine.
- Automatic lookups write nothing; only an explicit `/wiki-query` logs.
- No server-level instructions (per-session token cost).

`technical-considerations.md` drafted. A probe confirmed that a headless run can be isolated to one skill and a temporary vault. User review of the draft, applied:

- The synonym and `extract` retries had no support in the usage data. Missed searches were replayed: phrases miss because matching is literal; a missed single word means stop. `functional-spec.md` 2.2 changed to match.
- Tool and skill descriptions follow the two guides the user named. The trigger test gained near-misses, three runs, and a train/validation split.

- Test cost: repeats share the prompt cache, runs stop early, one tuning round, $6 limit. More rounds need a new approval.

User accepted `technical-considerations.md`, the changed retry rule, and the test on Sonnet with a $6 limit. `tasks.md`: four slices. The prompt set and the new wording have separate authors, so neither is fitted to the other. Next: implement.

## implement

User review of the first drafts, applied:

- The test runs on the committed demo vault. Near-misses are real requests; recall prompts keep the user's phrasing but ask about the demo's invented projects. Nothing about a real machine or server is kept.
- The harness is reusable and committed in `scripts/agent_eval/`, with saved results.
- No training/validation split. The test checks whether the agent looks, with which words, and whether it finds the page.
- The skill description is the user's own text.
- Paid runs, each approved by the user: first pass (40 runs), three checks of the blank search calls (18 runs), full test (120 runs). Results are in `scripts/agent_eval/results.csv`.
- Full test on Sonnet: agents looked in the wiki in 50% of the recall runs with the old wording and 70% with the new. No lookups on near-misses with either.
- Blank search calls: the agent calls `wiki_search` before Claude Code has loaded its parameters. Seen in 3 of 6 runs with deferred tools, in 0 of 6 with tools loaded up front, and in 0 of 6 with a direct request to search. The server rejects the call, and every agent then searched correctly. It happens with both wordings.

The user declined another wording round: commit the findings, review, open the PR, then file one issue with ideas for later. Written: `docs/maintainers/AGENT-RECALL.md`, reference docs, `CHANGELOG.md`.

## verify

Criteria met, except three marked in `functional-spec.md`: lookups without a hint reach 50%, page citations are unreliable when the agent skips the skill, and the follow-up issue comes after the PR. The user replaced the smoke confirm with the test results.

## local-review

Review file (gitignored): `context/spec/394-agent-recall-adoption/review.md`. Verdict: Comment. 0 blockers, 7 nits. Keep/drop: the user kept all; all applied. The main one: `/wiki-query` now resolves the vault before it writes.

## commit-push

Issue link: `Closes #394`. The issue asks for the written finding, a PR for the skill change, and the rewrite-or-new note; all are here. The follow-up issue is filed right after the PR, as the user asked. Next: open the PR and wait for CI.
