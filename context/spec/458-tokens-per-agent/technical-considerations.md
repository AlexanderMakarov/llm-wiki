# Technical Specification: Tokens per agent in the Tokens hint, and a tokens heatmap on Activity

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

This is L2/L3 display work on data already stored in `usage/session-tokens.json`. Build-time Python and the viewer's sidecar refresh must emit the same Tokens hint. Analytics Activity gains a tokens heatmap from existing `days` buckets. Heatmap cell tooltips start using the chart unit. No sync, schema, or migration change. Day attribution stays `last_activity_utc`. Exact timestamps or even lifetime spread are #459.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### Tokens hint (Home and Analytics)

Both cards already share `render_site_token_stat_grid` → `render_token_coverage_hint` in `llmwiki/viz_tokens.py`. The viewer rewrites the same hint in `refreshTokensFromSidecar` / `coverageLines` in `llmwiki/render/js.py`.

Change `format_token_coverage_measured_known` and `coverageLines` together:

- Include only agents with `measured > 0`.
- Amount = `by_agent[agent].totals.sum` (treat missing as 0).
- Share denominator = usage `totals.sum` (the headline). If that sum is 0, omit the share.
- Share = integer percent, round-half-up, so Python and JS agree (`Math.round` / `floor(x + 0.5)`). Displayed shares need not add to 100.
- Compact amounts via existing `format_tokens` / JS `formatTokens`.
- Sort by amount descending, then agent key for ties.
- Line shape (invented numbers): `- Claude Code: 4.1B tokens (82%), 120/150 sessions (since 2026/03/01)`.
- Keep the `(since …)` suffix only when `known > measured`, as today.

`render_token_coverage_hint` still wraps: `Measured on sessions`, agent lines, `TOKEN_COVERAGE_OTHER_AGENTS_LINE`, then `extra_lines` (`TOKEN_THROUGHPUT_HINT_LINE` on the Tokens card).

Client refresh currently drops the throughput line. Rebuild `data-hint-html` with the same four parts as build time, including that line. Keep `OTHER_LINE`.

When `by_agent` has no measured rows, keep the static encyclopedia fallback.

### Agents Tokens heatmap

Load `session_tokens_usage` in `render_analytics` **before** building `activity_heatmaps` (today it loads after).

Add a helper that turns `days[YYYY-MM-DD][agent].sum` into `dict[date, int]` by summing agents. Insert **Agents Tokens** immediately after **Agents Sessions** when any day total is > 0. Omit the card otherwise.

Pass `unit="tokens"` into `activity_heatmap_div`. Heatmap remains static SVG and updates on `build`, like the other Activity heatmaps. The Tokens card still refreshes from `site/session-tokens.js`.

Caption: keep `{label} · last 18 months`, and add a second muted line on this card only: tokens land on the session's last-activity UTC day, which can differ from the session date used by Agents Sessions.

Day tooltip: combined compact total only. No per-agent split.

### Heatmap units and compact token values

`render_heatmap` gains `unit: str = "sessions"` and uses it in cell `<title>` text. Singularize only `sessions` (`1 session` / `N sessions`). Other units stay invariant (`1 calls` is already how totals lines work; do not invent new grammar here).

`activity_heatmap_div` passes its `unit` through to `render_heatmap`.

When `unit == "tokens"`, format cell counts, the totals-line total, and the busiest-day value with `format_tokens`. Other heatmaps keep raw integers.

Project-page heatmaps keep the default `sessions` unit.

### Agents Sessions name and Last 7 days avg hint

Rename the session-count heatmap label and tooltip prefix from Agents Activity to Agents Sessions in `render_analytics` and `render_project_page`.

`compute_seven_day_pace` reads the same `days` buckets, so the `metric-weekly-pace` entry in `llmwiki/render/ui_hints.py` states the last-activity UTC day rule. Home and Analytics share that registry entry.

### Docs and changelog

- `docs/reference/ui.md`: Tokens hint now includes per-agent amounts and shares; Activity lists **Agents Tokens** after **Agents Sessions**; last-activity day rule.
- `CHANGELOG.md` under `## [Unreleased]` **Added**, plus **Changed** for the Agents Sessions rename.
- Optional one-line note in `docs/reference/state-persistence.md` that Analytics now renders `days` as the tokens heatmap. Not required if `ui.md` covers the reader-facing rule.

### Files

| Path | Responsibility |
|---|---|
| `llmwiki/viz_tokens.py` | Hint lines: amounts, shares, sort |
| `llmwiki/render/js.py` | Matching client hint + keep throughput line |
| `llmwiki/viz_heatmap.py` | Unit on tooltips; compact token formatting; optional caption note |
| `llmwiki/build.py` | Load usage before Activity; insert Agents Tokens heatmap; rename Agents Sessions |
| `llmwiki/render/ui_hints.py` | Last-activity rule in the Last 7 days avg hint |
| `tests/test_seven_day_pace.py` | Last 7 days avg hint copy |
| `tests/test_viz_tokens.py` | Hint amounts/shares; headline agreement |
| `tests/test_session_tokens_wiring.py` | Hint strings; JS refresh keeps throughput + new lines |
| `tests/test_viz_heatmap.py` | Unit in tooltips; compact token values |
| `tests/test_build_analytics.py` | Heatmap present/absent and order |
| `docs/reference/ui.md` | Reader-facing Analytics copy |
| `CHANGELOG.md` | Unreleased Added |

---

## 3. Impact and Risk Analysis

- **System Dependencies:** `usage/session-tokens.json` aggregates (`by_agent[*].totals.sum`, `days[*][*].sum`, `totals.sum`). Home and Analytics Tokens cards. Viewer sidecar refresh. Existing Activity heatmaps and project-page session heatmaps.
- **Potential Risks & Mitigations:**
  - Python/JS hint drift: change both formatters in one slice; assert the same line shape in wiring tests; JS refresh test must include the throughput line.
  - Headline vs agent sums: read agent amounts from `by_agent[*].totals.sum` and the headline from `totals.sum`; tests assert unrounded agent sums equal the headline on a usage-file fixture.
  - Tooltip unit regression on session heatmaps: default `unit="sessions"`; keep existing singular/plural session tests.
  - Compact format mismatch: reuse `format_tokens` / `formatTokens`; do not invent a second token formatter.
  - Heatmap built before usage is loaded: move the existing `load_session_tokens` call above Activity.
  - Vault I/O: still one load of `session-tokens.json` per Analytics render.

---

## 4. Testing Strategy

Extend the four test modules named in #458. Follow `docs/CODING_STANDARDS.md`: behaviour tests, one-sentence docstrings, fail if the new rule is removed.

- Hint lines include compact amount, integer share, coverage, largest-first order; fallback encyclopedia unchanged when no measured rows.
- Unrounded per-agent amounts add up to the headline on a usage-file fixture.
- Built hint HTML and the strings the JS refresh would write both include throughput, other-agents, and the new agent lines.
- `render_heatmap(..., unit="calls")` tooltips say `calls`, not `sessions`. Token unit uses `format_tokens`.
- Analytics HTML contains **Agents Tokens** after **Agents Sessions** when days have tokens, and omits it when they do not.
- `docs/reference/ui.md` mentions the last-activity day rule (docs assertion only if an existing docs test already covers that page; otherwise the spec review checks the prose).

No new runtime dependencies. Verify with `ruff check llmwiki tests scripts` and `python3 -m pytest tests/ -q`. UI: `python3 -m llmwiki build --vault "$TMP_VAULT"` then open `$TMP_VAULT/site`.
