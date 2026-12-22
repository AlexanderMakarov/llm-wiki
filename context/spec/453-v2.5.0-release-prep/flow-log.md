# Flow log — #453 v2.5.0 release prep

## #449 refresh_demo.py import path — diagnose
- symptom: on the v2.5.0 release cut, `python3 scripts/refresh_demo.py` ran every remove/add, then crashed with `ModuleNotFoundError: No module named 'llmwiki'` before synth
- root cause: #385 added an in-function `from llmwiki.synth.state_backfill import …` in `_finish`; `python3 scripts/…` puts `scripts/` on `sys.path`, not the repo root. Tests load the module via importlib from a repo-root pytest run, so the import always resolved there
- workaround used on the cut: `PYTHONPATH=<repo> python3 scripts/refresh_demo.py --resume`

## #449 fix
- repo root on `sys.path` at load time (same pattern as `scripts/generate_demo_sessions.py`); import moved to module top
- regression: `test_script_runs_as_plain_python3_invocation` runs the script with `sys.executable -I` from a temp cwd; dropping the `sys.path` line fails it without an editable install (the minimal CI leg)
- CHANGELOG Unreleased *Fixed*, maintainer-only release note
- issue link: Relevant to #453 (release prep; issue closes with the release)

## #451 stale reference docs — diagnose
- source: document synthesis on the v2.5.0 demo refresh recorded both as real `## Contradictions` bullets
- `docs/reference/prompt-caching.md`: status line said "scaffold (v1.1.0)… backend lands in v1.2" while the batch section said the batch helpers were removed in v1.4.0; the rate table (Haiku input 0.80) no longer matched `llmwiki/model_pricing.csv` (1.0)
- `docs/reference/slash-commands.md`: `/wiki-init` seeds "nine navigation files" but lists six; `llmwiki init` writes index, log, overview plus six navigation files

## #451 fix
- prompt-caching: current status (helpers + estimator + rate card; no Anthropic HTTP backend), batch section says there is none, rate card points at the CSV instead of a copied table
- slash-commands: "six navigation files"
- review follow-up: name the `cursor_cli` backend; drop the duplicate "never shipped" batch bullet
- issue link: Relevant to #453

## post-tag CI — release order
- symptom: CI on `main` failed after the v2.5.0 push: `test_real_changelog_parses` found an empty Unreleased on `chore(demo): re-synthesize UPGRADING…`, which followed the `release(v2.5.0):` commit
- root cause: the release commit renamed `docs/UPGRADING.md` headings; that product doc has a demo copy, so the demo went stale and needed a re-synth commit after the bump
- fix: confirm the version before the demo refresh, rename UPGRADING headings in their own commit before it, keep the release commit to version files + CHANGELOG (skill + `RELEASE_PROCESS.md`). The test stays strict: empty Unreleased only on `release(vX.Y.Z):`
- rejected: allowing `chore(demo):` subjects too (first draft of this PR) — it would also excuse a forgotten CHANGELOG entry on any demo commit
- separate-agent review: (1) the UPGRADING rename sat inside the demo-refresh step, so a demo opt-out skipped it; (2) RELEASE_PROCESS.md still confirmed the version under *Bump version*, after the demo. Fixed: version confirm + UPGRADING rename are their own early steps (skill step 2, Pre-flight checkboxes), run with or without the refresh; wordy lines shortened
