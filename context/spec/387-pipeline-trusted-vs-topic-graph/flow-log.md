# Flow Log — Issue #387: Home Pipeline trusted counts vs topic graph Knowledge metrics

## Step 1: Fetch & Normalize the Bug
- Ticket: https://github.com/AlexanderMakarov/llm-wiki/issues/387 (`bug`, `self-heal`, `OPEN`)
- Linked: #248 (`CLOSED`, PR #388 merged 2026-11-05)
- Summary: Home Knowledge card shows topic-graph `Entities · Concepts · Other`, while `synth.pipeline` exposes on-disk `trusted_entities` / `trusted_concepts` file counts under `wiki/entities/` and `wiki/concepts/`. Operators can be misled when disk and topic-graph counts diverge.
- Next: Step 2 (resume-detection)

## Step 2: Detect the Entry Point
- Issue #387 is `OPEN`; no PR exists for #387.
- Allocated fix-as-spec directory `context/spec/387-pipeline-trusted-vs-topic-graph/` (`SPEC_NAME=387-pipeline-trusted-vs-topic-graph`). Owning behavioral amendment lives in `context/spec/248-wiki-site-search-corpus/functional-spec.md` (2026-11-04 amendment).
- Next: Step 3 (workspace)

## Step 3: Prepare the Workspace
- `BRANCH=fix/387-pipeline-trusted-vs-topic-graph`
- `WT=.claude/worktrees/fix-387-pipeline-trusted-vs-topic-graph` (created from `origin/main` at `939ebbe`)
- `TMP_VAULT=$WT/.worktree-vault` (initialized with `config.json` pointing to throwaway vault)
- Next: Step 4 (diagnose)

## Step 4: Diagnose
- Delegated to `explore` subagent.
- Root causes and divergences confirmed:
  1. `llmwiki/build.py:2103-2104` (`render_analytics`): `int(wv.get("topic_entities") or wv.get("trusted_entities") or 0)` uses truthy `or`, so when `topic_entities == 0` and `trusted_entities > 0`, Analytics silently falls back to `trusted_entities` while Home (`render_index`) displays `0`.
  2. `llmwiki/candidates.py:267-276` (`_count_trusted_pages`): only skips `_context.md`, whereas `scan_pages` (`llmwiki/graph.py:193`) skips `README.md` and `_curated_pages` (`llmwiki/topics.py:391`) skips `_*.md`, causing spurious disk-vs-graph drift.
  3. `llmwiki/build.py:3571-3622` (`build_site`): writes `synth.pipeline` (`trusted_entities`, `trusted_concepts`) and copies `llmwiki-state.js` before computing `topic_graph`, so `synth.pipeline` does not expose `topic_entities`, `topic_concepts`, `topic_other` alongside the on-disk `trusted_*` counts.
  4. Stale/incomplete documentation and UI copy: `docs/reference/state-persistence.md` does not document `synth.pipeline.trusted_*` (on-disk) vs `topic_*` (topic-graph); `docs/reference/ui.md` still has stale `(hint includes stale count when > 0)` on the Knowledge card; `docs/architecture.md` and `llmwiki/agent_kit/commands/wiki-candidates.md` still mention the removed Home "Knowledge layer" table.
- Next: Step 5 (classify)

## Step 5: Classify — Conformance vs. Divergence
- Verdict: **Conformance** (no spec amendment needed; aligns code, `synth.pipeline` state schema, and reference docs with the #248 2026-11-04 amendment and #321 Home layout).
- Fix shape: Option B + lightweight Hybrid in `build_site` — fix Analytics `0`-fallback parity bug, align `_count_trusted_pages` exclusions (`_*.md`, `README.md`), populate `topic_entities`/`topic_concepts`/`topic_other` on `synth.pipeline` during `build_site` alongside on-disk `trusted_entities`/`trusted_concepts`, and update reference docs + `CHANGELOG.md`.
- Next: Step 6 (fix)

## Step 6: Fix
- Delegated to `generalPurpose` subagent.
- Modified:
  - `llmwiki/build.py`: explicit key/non-`None` check for `topic_entities`/`topic_concepts` in `render_analytics` (preserves `0` parity with Home); hoisted single `build_topic_graph` + `topic_knowledge_metrics` in `build_site` ahead of `_refresh_candidate_review_snapshot` and `copy_state_sidecar_to_site` so `synth.pipeline` persists `topic_entities`/`topic_concepts`/`topic_other` alongside on-disk `trusted_entities`/`trusted_concepts`.
  - `llmwiki/candidates.py`: `_count_trusted_pages` now skips `_*.md` and `README.md` to match `scan_pages` and `_curated_pages`.
  - `docs/reference/state-persistence.md`, `docs/reference/ui.md`, `docs/architecture.md`, `llmwiki/agent_kit/commands/wiki-candidates.md`, `CHANGELOG.md`: unified disk vs topic-graph count documentation and removed obsolete Home Knowledge layer table references.
- Checks: `ruff check llmwiki tests scripts` clean; targeted pytest 161 passed.
- Next: Step 7 (regression-test)

## Step 7: Regression Test
- Delegated to `testing-expert` subagent.
- Added 4 regression tests:
  - `tests/test_candidates.py`: `test_count_trusted_pages_skips_underscore_files_and_readme`, `test_candidate_review_summary_excludes_draft_and_readme`
  - `tests/test_build_analytics.py`: `test_render_analytics_explicit_zero_topic_entities_not_overridden_by_trusted`, `test_build_site_writes_topic_metrics_into_pipeline_and_sidecar`
- Checks: `ruff check llmwiki tests scripts` clean; targeted pytest 163 passed (4 new passed).
- Next: Step 8 (verify-criteria)

## Step 8: Verify the Touched Criteria
- Verified on `$TMP_VAULT` with `_draft.md`, `README.md`, `Alpha.md` (entity), `Beta.md` (concept), and 2 sources citing `[[UnpromotedTopic]]`:
  - `python3 -m llmwiki build --vault "$TMP_VAULT"` succeeded (116 HTML files).
  - `llmwiki-state.json` `synth.pipeline`: `trusted_entities=1`, `trusted_concepts=1`, `topic_entities=1`, `topic_concepts=1`, `topic_other=1`; `site/llmwiki-state.js` includes `topic_entities`/`topic_concepts`/`topic_other`.
  - `site/index.html` and `site/analytics.html` both render Knowledge card `1 · 1 · 1` with `metric-knowledge` hint distinguishing topic-graph counts from on-disk totals.
- Full static gate in worktree: `ruff check llmwiki tests scripts` clean; `python3 -m pytest tests/ -q` exited 0 (full unit suite green).
- Live-vault smoke check passed (state backed up before build): `build` succeeded cleanly; `synth.pipeline` exposes both on-disk `trusted_*` counts and build-time `topic_*` counts; Home and Analytics Knowledge cards render matching topic-graph totals.
- Next: Step 9 (amend-spec — skipped for Conformance) -> Step 9b (local-review)

## Step 9b: Local Review
- Dispatched independent `code-reviewer` subagent.
- Review file: `context/spec/387-pipeline-trusted-vs-topic-graph/review.md`
- Verdict: `Request changes` (1 Blocker, 5 Nits)
- Awaiting dedicated keep/drop decision from operator.
- Keep/drop decision: kept all findings (B1 CHANGELOG unreleased rule, N1 preserve `topic_*` in `synth`/`synth --estimate`, N2 shared `_knowledge_card_counts` DRY helper, N3 exact assertions, N4 standalone `# @spec:` + one-sentence docstrings, N5 stage `flow-log.md` only).
- Applied via `generalPurpose` subagent; re-running full static gate (`ruff` + `pytest`).

## Step 10: Commit & Push
- Issue link keyword: `Closes #387` — every requested outcome in #387 is delivered (aligned `synth.pipeline` with build-time `topic_*` counts preserved across `synth`, aligned `_count_trusted_pages` exclusions, unified Home/Analytics Knowledge card extraction, and documented on-disk vs topic-graph counts across reference docs).
- Branch: `fix/387-pipeline-trusted-vs-topic-graph`
- Staged via path-aware adds (excluding `review.md`, `config.json`, `.worktree-vault/`).
- Next: Step 11 (remote-gates) — stop writing to tracked flow-log once PR is open.
