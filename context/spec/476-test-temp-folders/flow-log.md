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
