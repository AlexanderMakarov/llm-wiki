# Flow log — #452 contradictions (v2.5.0 part)

- Ticket: https://github.com/AlexanderMakarov/llm-wiki/issues/452
- Branch: `feat/452-contradictions-semantic`
- WT: `.claude/worktrees/feat-452-contradictions-semantic`
- TMP_VAULT: `.claude/worktrees/feat-452-contradictions-semantic/.worktree-vault`
- MAIN: `<main checkout>`

## fetch-ticket / resume-detection / workspace

- Issue open, no spec, no merged PR. #450 closed (superseded), #451 open (doc defect fixes, unrelated scope).
- Worktree created from origin/main 8b3edce; throwaway vault initialised.

## specs: functional-spec (approved)

- `context/spec/452-contradictions-v250/functional-spec.md`.
- Decisions: split. v2.5.0 = fixed "not checked against existing wiki content" sentence, remove #308 rule-6 internal-contradiction behaviour, lint `contradiction_detection` informational (never fails, no regex filler guessing), no migration. Full design (semantic detection, in-document, claim relationships, review page, annotations, migration, batching) filed as #454.
- Next: `/awos:tech`.

## specs: technical-considerations (approved) + tasks

- `technical-considerations.md`: shared fixed-sentence constant; prompts state it verbatim; synth `_build_source_page` inserts the section when missing and drops the sentence next to real content; lint `contradiction_detection` info-only, exact-string, ONE summary finding per run (user choice); docs/agent kit/CLAUDE/AGENTS/CHANGELOG updated; no demo re-synth.
- `tasks.md`: 4 slices (lint, synth+prompts, docs, feature testing).
- Next: commit specs, then `/awos:implement`.
