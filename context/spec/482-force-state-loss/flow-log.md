# Flow log: #482

- **Workspace** — branch `fix/482-force-state-loss`, `WT=.claude/worktrees/fix-482-force-state-loss`, `TMP_VAULT=.worktree-vault`, `MAIN=<main checkout>`.
- **Diagnose** — reproduced through the CLI with a temp home and vault, for `--adapter`, `--project`, and `--since`. Cause: `convert_all` starts a forced run from an empty stamp map, and `save_state` replaces `sync.files` with it. Second part: the pre-#475 Gemini adapter stamped files under the same keys the new one uses.
- **Classify** — conformance. #475 R1 already promises the import; no functional spec covers forced-run stamps, so there is none to amend.
- **Decisions** — a forced run keeps the stamps of sessions it did not handle and drops those of sessions that failed or are live. Each adapter has a reader version, stored in `sync.adapters`; a newer reader ignores the older one's stamps once. No migrate command: the next plain `sync` heals the vault.
- **Fix** — `convert.py` always loads stamps; a forced run drops only those of sessions it attempts. `reader_version` on adapters, 2 for Gemini. A dry run no longer writes the legacy-key migration.
- **Regression tests** — `tests/test_force_counters.py`, `tests/adapters/test_gemini_cli.py`: 6 cases, 5 fail on the old code, 1 guards the retry of failed files.
- **Verify** — full suite and ruff green. CLI with temp homes: forced runs by adapter, project, and date keep all stamps, and the next sync converts 0. Upgrade check with real old code: pre-#475 sync, then `main` imports nothing, then this branch imports the page once.
- **Smoke** — run on the live vault by the agent at the user's request, after a backup: a forced Gemini sync kept every other agent's stamps and page dates.
- **Local review** — `context/spec/482-force-state-loss/review.md` (session-only): Approve, 0 Blockers, 2 Nits. User kept both: N1 by wording (an unreadable session is retried even under another `--project`), N2 as a dry-run test that fails on the old code.
- **Commit** — keyword `Closes #482`: both parts of the issue are delivered. Next: PR and CI.
- **PR feedback (user)** — dropped the per-adapter reader version: lasting machinery for a one-time gap. An old stamp cannot be told from a new one without guessing. The upgrade guide gives `sync --adapter gemini_cli --force` instead, which this fix makes safe. Checked with real pre-#475 code: the forced run imports the skipped conversation once.
