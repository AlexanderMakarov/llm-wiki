# Tasks: Tokens per agent in the Tokens hint, and a tokens heatmap on Activity

- [x] **Slice 1: Tokens hint shows per-agent amounts and shares, and stays the same after refresh**
  - [x] Update `format_token_coverage_measured_known` in `llmwiki/viz_tokens.py` and `coverageLines` / `refreshTokensFromSidecar` in `llmwiki/render/js.py` together. Measured agents only. Amount from `by_agent[agent].totals.sum`. Share is integer percent of headline `totals.sum`, round-half-up. Compact amounts via `format_tokens` / `formatTokens`. Sort by amount descending, then agent key. Line shape: `- Claude Code: 4.1B tokens (82%), 120/150 sessions (since 2026/03/01)`. Keep `(since …)` only when `known > measured`. Client refresh must rewrite the hint with `Measured on sessions`, agent lines, other-agents line, and `TOKEN_THROUGHPUT_HINT_LINE`. Extend `tests/test_viz_tokens.py` and `tests/test_session_tokens_wiring.py` so they fail if amounts, shares, sort, headline agreement, or the post-refresh throughput line are missing. Keep the encyclopedia fallback when no measured rows exist. **[Agent: python-pro]**
  - [x] Verify: `ruff check llmwiki tests scripts` and `python3 -m pytest tests/test_viz_tokens.py tests/test_session_tokens_wiring.py -q`; delete any scratch output. **[Agent: python-pro]**

- [x] **Slice 2: Activity heatmaps use the right unit, and Agents Tokens appears when token days exist**
  - [x] Pass `unit` through `render_heatmap` cell tooltips (default `sessions`; keep singular `session`). `activity_heatmap_div` forwards `unit`. When `unit == "tokens"`, format cell counts and the totals/busiest values with `format_tokens`. Load `session_tokens_usage` in `render_analytics` before Activity. Sum `days[day][agent].sum` into daily totals. Insert **Agents Tokens** directly after **Agents Sessions** when any day total is > 0; omit otherwise. Caption note on that card: tokens land on last-activity UTC day, which can differ from Agents Sessions session date. Day tooltip is the combined compact total only. Project-page heatmaps stay on `sessions`. Extend `tests/test_viz_heatmap.py` and `tests/test_build_analytics.py`. **[Agent: python-pro]**
  - [x] Verify: `ruff check llmwiki tests scripts` and `python3 -m pytest tests/test_viz_heatmap.py tests/test_build_analytics.py -q`; delete any scratch output. **[Agent: python-pro]**

- [x] **Slice 3: Docs and changelog describe the new Tokens hint and heatmap**
  - [x] Update `docs/reference/ui.md` (Tokens hint amounts/shares; Activity lists Agents Tokens after Agents Sessions; last-activity UTC day rule). Add an Unreleased **Added** entry in `CHANGELOG.md`. Optionally note in `docs/reference/state-persistence.md` that Analytics renders `days` as the tokens heatmap. Follow markdown prose rules: concise, no hard wrap. **[Agent: generalPurpose]**
  - [x] Verify: confirm `docs/reference/ui.md` and `CHANGELOG.md` mention the hint amounts, Agents Tokens heatmap, and last-activity day rule; run `python3 -m pytest tests/ -q` for docs/changelog tests. **[Agent: generalPurpose]**

- [x] **Slice 3b: Agents Sessions name and Last 7 days avg hint**
  - [x] Rename Agents Activity to Agents Sessions on Analytics and project pages. Add the last-activity UTC day rule to `metric-weekly-pace` in `llmwiki/render/ui_hints.py`. Update docs, changelog, `tests/test_build_analytics.py`, and `tests/test_seven_day_pace.py`. **[Agent: python-pro]**
  - [x] Verify: `ruff check llmwiki tests scripts` and `python3 -m pytest tests/test_build_analytics.py tests/test_seven_day_pace.py -q`. **[Agent: python-pro]**

- [x] **Slice 4: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [x] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 458-tokens-per-agent` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [x] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
