# Technical Specification: Weekly tokens per agent on Activity

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

This is L2 display work on `days[YYYY-MM-DD][agent].sum` in `usage/session-tokens.json`, which already holds the split. A new module renders a static stacked-bar SVG at build time. It takes its weeks and column positions from the heatmap module, so both charts share one grid. There is no sync, schema, migration, or JavaScript change.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### Shared grid

`llmwiki/viz_heatmap.py` stays the owner of the time axis. The new chart reuses its window, column count, and layout constants. These pieces move out of the heatmap code so both charts call them:

- the x position of a week column
- the month labels
- the SVG frame: outer size, accessible label, and text style
- the Activity card markup
- the token-day parser

Heatmap output does not change. #470 can then change the week start in one module.

`render_analytics` picks one end date and passes it to every Activity chart. `activity_heatmap_div` gains an optional `end_date` for this. Otherwise a build that crosses UTC midnight could shift one chart by a week.

Both SVGs have the same outer width and sit in the same card style, so they shrink by the same factor and stay aligned in a narrow window.

### Weekly data

A helper turns `days` into one `{agent: tokens}` mapping per week column. It skips days outside the window, bad dates, and non-positive amounts, as `token_day_counts` does.

### Chart

New module `llmwiki/viz_weekly_tokens.py`, one public function that returns the card.

| Part | Behaviour |
|---|---|
| Bars | One stacked column per week, `CELL_SIZE` wide, linear scale from zero to the tallest week. Agents are ordered by total in the window, largest at the bottom, ties by agent key. |
| Segments | Separated by a 1px gap in the card color where the segment is tall enough. A positive amount is always at least 1px tall. |
| Scale | A thin line at the top of the plot with the tallest week's compact amount, plus a baseline. |
| Tooltip | A transparent full-height hit area per non-empty week with a native `<title>`: `Agents Tokens weekly 2026-07-19 to 2026-07-25 — 1.2M tokens`, then one line per agent, largest first. The current week ends at the build date. |
| Legend | HTML below the SVG: color swatch, agent name, compact total. Text uses the normal text colors. |
| Accessibility | `role="img"` and an `aria-label` with the date range, like the heatmaps. The legend is real text. |

Compact amounts use `format_tokens`. Agent names use the Tokens hint's helper, made public as `agent_display_name` in `llmwiki/viz_tokens.py`.

### Agent colors

Each agent has a fixed color, so a color never changes when another agent overtakes it. The agent badge colors are not reused: as fills, several of them are too close to tell apart.

| Agent | Light | Dark |
|---|---|---|
| Claude Code | `#257de0` | `#338ced` |
| Codex CLI | `#e0561a` | `#e76624` |
| Cursor CLI | `#009a7d` | `#00a888` |
| Cursor IDE | `#b07c00` | `#d28e05` |
| Gemini CLI | `#e0609a` | `#e24d8b` |
| OpenCode | `#008a17` | `#0aac23` |
| OpenClaw | `#6a4ce2` | `#9887ef` |
| Copilot Chat | `#ec4647` | `#eb6263` |
| Copilot CLI | `#882266` | `#aa11cc` |
| ChatGPT | `#666600` | `#776600` |
| Agent without a built-in adapter | muted gray | muted gray |

The colors are CSS custom properties in `llmwiki/render/css.py`, defined for light, dark, and system-dark, next to `--heatmap-0..4`. In table order they pass the contrast and color-blindness checks on the site's card backgrounds. The first three also pass in any stacking order.

### Visibility

The chart is appended in the same `if` branch as the Agents Tokens heatmap, directly after it. If all tokens are older than the window, both cards show with no data and a `0 tokens` line.

### Files

| Path | Responsibility |
|---|---|
| `llmwiki/viz_weekly_tokens.py` | New: weekly buckets, SVG, legend, card |
| `llmwiki/viz_heatmap.py` | Shared column position and month labels; optional `end_date` on the card |
| `llmwiki/viz_tokens.py` | Public `agent_display_name` |
| `llmwiki/build.py` | One end date; insert the card |
| `llmwiki/render/css.py` | Agent chart colors, legend styles |
| `tests/test_viz_weekly_tokens.py` | New: buckets, alignment, stacking, tooltip, legend |
| `tests/test_build_analytics.py` | Present, absent, order; docs assertion |
| `docs/reference/ui.md` | Activity section |
| `CHANGELOG.md` | Added entry under Unreleased |

---

## 3. Impact and Risk Analysis

- **System Dependencies:** `days` buckets in `usage/session-tokens.json`; the Activity section; the heatmaps on Analytics and project pages, through the shared helpers.
- **Potential Risks & Mitigations:**
  - Charts drift apart: one grid owner, one end date, and a test that compares column positions in both SVGs.
  - Refactoring changes the heatmaps: existing heatmap tests must pass unchanged.
  - One huge week flattens the rest: accepted with a linear scale, because stacked bars on a log scale misstate the split. Tooltips give exact amounts.
  - Two agents outside the color table look alike: they keep separate names in the legend and tooltip. Only agents without a built-in adapter are outside the table.
  - Printing is grayscale, so agents can look alike on paper: the legend still lists their totals.

---

## 4. Testing Strategy

- Saturday and the next day fall in neighboring weeks; days outside the window are ignored.
- Every week column has the same x position and outer width as in the heatmap for the same end date.
- Segment heights are proportional to tokens; the largest agent is at the bottom in every week, including a week where another agent leads.
- The tooltip shows dates, total, and agents, largest first; an empty week has no bar or tooltip.
- An agent keeps its color when the ranking changes.
- Analytics shows the chart directly after Agents Tokens, and shows neither without tokens.
- Playwright on a built throwaway site: compare rendered column positions of both charts at desktop and phone widths, and check light and dark themes by screenshot.

No new runtime dependencies. Run `ruff check llmwiki tests scripts` and `python3 -m pytest tests/ -q`.
