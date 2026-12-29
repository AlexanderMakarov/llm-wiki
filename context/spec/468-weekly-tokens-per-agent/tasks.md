# Tasks: Weekly tokens per agent on Activity

- [x] **Slice 1: Activity shows the weekly stacked chart, aligned with the heatmaps**
  - [x] Share the time axis: extract the week-column x position and the month labels from `render_heatmap` in `llmwiki/viz_heatmap.py`, add an optional `end_date` to `activity_heatmap_div`, and make `agent_display_name` public in `llmwiki/viz_tokens.py`. Add `llmwiki/viz_weekly_tokens.py` (weekly buckets, stacked SVG, scale, tooltips, legend, card), the agent colors and legend styles in `llmwiki/render/css.py`, and insert the card after **Agents Tokens** in `render_analytics` with one end date for all Activity charts. Add `tests/test_viz_weekly_tokens.py` and extend `tests/test_build_analytics.py`. Existing heatmap tests pass unchanged. **[Agent: python-development:python-pro]**
  - [x] Update the Activity item in `docs/reference/ui.md` and add an Unreleased **Added** entry with a release note in `CHANGELOG.md`. **[Agent: python-development:python-pro]**
  - [x] Verify: `ruff check llmwiki tests scripts` and `python3 -m pytest tests/ -q`; delete scratch output. **[Agent: python-development:python-pro]**

- [x] **Slice 2: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [x] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 468-weekly-tokens-per-agent` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [x] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
