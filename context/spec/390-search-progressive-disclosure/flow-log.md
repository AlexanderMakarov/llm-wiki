# Flow log — 390-search-progressive-disclosure

## fetch-ticket / resume-detection / workspace (2027-01-01)

- TICKET_ID: 390 (enhancement → `/implement-feature`); issue open, no prior PR or spec. #393 merged, so no UI conflict remains; #392 open and independent.
- BRANCH: feat/390-search-progressive-disclosure
- WT: .claude/worktrees/feat-390-search-progressive-disclosure
- TMP_VAULT: .worktree-vault
- MAIN: <main checkout>

## specs: functional (2027-01-01)

- Produced: functional-spec.md (In Review).
- Measured read-only on a 3,453-page wiki: common-word match responses 29–43 KB today; 10 pages × 2 lines × 200 chars gives 1.2–3.7 KB. Page size p99 5.2 KB; raw sessions up to 1.8 MB.
- Functional spec accepted by the user (document-only). Decisions accepted: long pages split by default; JSON output shares the limits; session and metadata lists out of scope.
- Next: `/awos:tech`.

## specs: technical (2027-01-01)

- Produced: technical-considerations.md (In Review).
- Decisions: matching engine untouched (#248 parity); new pure `llmwiki/search/disclosure.py`; `offset` on `wiki_search`, `start_line`/`start_char` on `wiki_read_page`; `path — title` result lines kept because `scripts/agent_eval` parses them; CLI `llmwiki search` output unchanged.
- Technical spec accepted by the user (document-only), with one change: compact site rows, at most 4 lines collapsed, the expand control sits on the details line. Limit of 10 results kept.
- Next: commit specs with tasks, then `/awos:implement`.

## tasks + commit-specs (2027-01-01)

- Produced: tasks.md, 6 slices. No tasks approval gate in this flow.
- Next: `/awos:implement`, slice 1.

## implement: slices 1–5 (2027-01-01)

- Slices 1, 2, 4 (MCP, telemetry, Analytics) and slice 3 (palette) built by two subagents in parallel; diffs read by the orchestrator. Slice 5 (docs) written in the main context.
- Kind labels are cut to 40 characters so one result always fits the budget. Page shortcuts are off whenever the palette is open, not only while focus is inside it.
- `pytest-bdd` is missing locally; palette e2e ran in a throwaway venv.
- Next: slice 6, feature testing.

## implement: slice 6 + verify (2027-01-01)

- Every acceptance criterion is mapped to a passing test or a browser check; one whole-feature journey test added. Full suite (without e2e) and ruff pass.
- Live wiki, read-only: "docker" answers 2,862 characters in text; 43 pages once each over 5 answers; the largest session rejoins exactly from 94 parts. Search time is about 3 s, the same as on main.
- Browser, demo vault from disk, 1280 and 375 px: rows take at most 4 lines; click, Enter, and Space toggle; no page errors.
- Known limit: the site index stores most session and document text as one line, so few Site rows have lines to expand.
- Roadmap has no item for #390. Screenshots kept out of the repo.
- Next: user smoke confirm, then local review.

## smoke confirm (2027-01-02)

- User checked a site built from a copy of the live vault and confirmed it. The copy is deleted.
- Next: local review (`review.md`, session-only), then a dedicated keep/drop ask.

## local-review (2027-01-02)

- Verdict: Comment; 0 blockers, 3 nits. Review file: context/spec/390-search-progressive-disclosure/review.md (session-only, not committed).
- keep/drop: keep all. For nit 1 the user asked to check the offset instead of adding a continuation marker: records store the request's `offset`, and the counters decide.
- Applied: later parts of a search or page no longer count as retrievals; line counts say "or more" when the search was cut; two stale tool summaries updated.

## commit-push (2027-01-02)

- Link keyword: `Closes #390` — the response limits, opening in parts, site expand, Analytics count, docs, and tests the issue asks for are all delivered. Ranked search belongs to #392.
- Next: rebase on main, static gate, push, open PR, watch checks.

## second review on PR #490 (2027-01-02)

- Independent review: approve, 5 minor findings. The user asked to fix all. Fixed: a stopped search with few results says "at least"; a match deep in a long line gets `start_char`; zero-hit rate leaves out later parts; the first open from each search is a read; a mouse click on `+N lines` keeps focus in the search box.
- Left out, already on main: reads of invalid UTF-8, the global 200-line cap.
