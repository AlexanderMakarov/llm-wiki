# Flow log — #432 fixture last_updated freshness

## fetch-bug
- BUG_ID: 432
- title: test: fixed last_updated fixtures age past content_freshness (90d) and break CI
- symptom: full-lint fixtures with hard-coded `last_updated` trip `content_freshness` after 90 days; CI fails with no product change
- related: #429 partial mitigation; lint rule `content_freshness`
- next: resume-detection

## resume-detection
- issue OPEN; no merged/open PR for #432
- SPEC_NAME: 432-fixture-last-updated-freshness (orphan fix-as-spec; no dedicated fixture-hygiene functional-spec)
- related context only: context/spec/150-vault-lint-rule-scoping (rule scoping, not fixture dates)
- next: workspace

## workspace
- BRANCH: fix/432-fixture-last-updated-freshness
- WT: .claude/worktrees/fix-432-fixture-last-updated-freshness
- TMP_VAULT: .claude/worktrees/fix-432-fixture-last-updated-freshness/.worktree-vault
- MAIN: <main checkout>
- next: diagnose

## diagnose
- reproduction: fixed `last_updated: 2026-08-26` + unscoped lint → warning when `(today - date).days > 90`; broke `test_lint_vault_settings` / `test_all_min_refs` post-merge of #428
- root cause: `llmwiki/lint/rules/content_freshness.py` (`STALE_DAYS=90`) + fixtures hard-coding ISO dates while asserting clean/exact warning counts
- #429 relativized two helpers inline; no shared `fresh_last_updated()` yet; remaining fragile: test_234_acceptance `_write_clean_wiki_page`, test_150 composed_vault Lonely, optionally e2e/conftest seeds
- intentional stale left alone (test_150 opt-out 2020-01-01; test_lint_rules ±days)
- next: classify

## classify
- verdict: orphan / no functional-spec to amend (test fixture hygiene; product rule already correct)
- SPEC_NAME: 432-fixture-last-updated-freshness
- next: fix

## fix
- added `tests/support/freshness.py` (`fresh_last_updated()` → today−7d ISO); import via `tests.support.freshness` (`tests/support/__init__.py` stays empty, matching other support modules)
- switched full-lint helpers: `tests/test_lint_vault_settings.py` `_page`, `tests/test_all_min_refs.py` `_entity`, `tests/test_234_acceptance.py` `_write_clean_wiki_page`, `tests/test_150_acceptance.py` composed_vault Lonely
- left alone: test_150 `2020-01-01` opt-out proofs; `tests/test_lint_rules.py` ±days unit tests; `tests/e2e/conftest.py` seeds (no unscoped lint / warning-count asserts)
- regression: `tests/test_fixture_last_updated_freshness.py` fails if guarded helpers reintroduce hard-coded `last_updated: 20xx-…`
- docs: CHANGELOG Unreleased *Fixed*; this flow-log
- next: verify

## regression-test
- added tests/test_fixture_last_updated_freshness.py — AST/source guard that listed full-lint helpers call fresh_last_updated() and have no hard-coded last_updated ISO date; Lonely page chunk check for test_150
- RED property: removing fresh_last_updated from a guarded helper fails the guard without waiting 90 days
- next: verify-criteria

## verify-criteria
- AC1 relative last_updated: helpers use fresh_last_updated() (today−7d) — verified via pytest on guard + test_a_clean_vault_passes_the_stricter_gate
- AC2 shared helper: tests/support/freshness.py
- AC3 optional maintainer check: shipped as unit guard test (not a separate script)
- evidence: pytest 5 passed on guard + clean-vault stricter gate
- awaiting smoke confirm before local-review
- next: smoke confirm → local-review

## smoke-confirm
- operator: proceed (tests already green in-session)
- next: local-review

## local-review
- verdict: Comment
- Blockers: 0
- Nits: 2
- keep/drop: keep all
- N1 applied: rewrote `tests/test_fixture_last_updated_freshness.py` from AST/source-string guard to product contract — `fresh_last_updated()` page → zero `content_freshness` issues; today−100d page → one warning; no other test source files read
- N2: commit hygiene only, not applied

## commit-push
- issue link keyword: Closes #432 — shared helper, full-lint fixture call sites, product contract regression, CHANGELOG; issue Expected items 1–3 delivered (optional maintainer check shipped as contract tests)
- staging: tests/support/freshness.py, updated test modules, CHANGELOG.md, context/spec/432-fixture-last-updated-freshness/flow-log.md; omit review.md
- next: remote-gates (after push + PR)
