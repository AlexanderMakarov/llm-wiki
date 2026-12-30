# Flow log — 476-test-temp-folders (#476)

## fetch-ticket / resume-detection
- Issue #476 open; labels: chore, important, planned (no `bug` → `/implement-feature`). No prior spec, branch, or PR.

## workspace
- BRANCH=`feat/476-test-temp-folders`
- WT=`.claude/worktrees/feat-476-test-temp-folders`
- TMP_VAULT=`$WT/.worktree-vault`
- MAIN=`<main checkout>`

## specs — functional
- User approved the draft as written: per-test settings and vault folders are always removed, also for a failing test.
- Next: `/awos:tech` (approval gate).

## specs — tech and tasks
- Trial full run showed that reused `tmp_path` names expose a stale path-keyed cache in `llmwiki/trace.py`.
- User chose to fix the cache in the product, and added a one-time cleanup of old test leftovers on the maintainer's machine to the scope.
- Decision: remove the cache instead of detecting vault changes, because every production caller already passes `index=`.
- Wrote `technical-considerations.md` and `tasks.md` (3 slices).
- Next: commit-specs, then implement.

## commit-specs / implement / verify
- Spec commit: `e0f72d58`. All three slices done.
- Full suite on the system Python, in four parallel parts: 7,286 tests green, no run folder content left. `ruff` clean.
- The checkout's `.venv` fails two tests on `origin/main` too: it has no `pip`, and its path is under a home directory. Not related to this change.
- Old test leftovers on the maintainer's machine deleted (about 681 MB).
- Next: smoke confirm, then local review.

## smoke confirm
- User asked the agent to run the local check and continue if it passes; no live site build needed. Check passed, temp folder empty.
- Next: local review.

## local-review
- Review file: `context/spec/476-test-temp-folders/review.md` (session-only). Verdict Approve; 0 Blockers, 2 Nits.
- Keep/drop: user kept both. N1: comment and spec now say that a fixture-setup error does not keep the folder. N2: new test file staged.

## commit-push
- Issue link keyword: `Closes #476`. Both requested changes and both "done when" points are delivered.
- Next: remote gates.
