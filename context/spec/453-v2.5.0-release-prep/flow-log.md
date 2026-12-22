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
- source: v2.5.0 demo docs refresh; with the fixed document prompt, two doc pages kept a real `## Contradictions`
- `docs/reference/prompt-caching.md`: status line said "scaffold (v1.1.0)… backend lands in v1.2" while the batch section said the batch helpers were removed in v1.4.0; the rate table (Haiku input 0.80) no longer matched `llmwiki/model_pricing.csv` (1.0)
- `docs/reference/slash-commands.md`: `/wiki-init` seeds "nine navigation files" but lists six; `llmwiki init` writes index, log, overview plus six navigation files

## #451 fix
- prompt-caching: current status (helpers + estimator + rate card; no Anthropic HTTP backend), batch section says there is none, rate card points at the CSV instead of a copied table
- slash-commands: "six navigation files"
- review follow-up: name the `cursor_cli` backend; drop the duplicate "never shipped" batch bullet
- issue link: Relevant to #453
