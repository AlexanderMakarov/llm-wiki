# Functional Specification: Weekly tokens per agent on Activity

- **Roadmap Item:** GitHub issue #468 — show token usage per week, split by agent, on Analytics → Activity.
- **Status:** Completed
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

Activity shows tokens per day with all agents combined. The per-agent split exists only as a lifetime total in the Tokens hint. A reader who sees a spike cannot tell which agent caused it.

Desired outcome: a weekly chart in Activity shows each agent's tokens on the same timescale as the heatmaps.

Success: a reader can point at a spike on the Agents Tokens heatmap, look at the same place on the weekly chart, and name the agent behind it.

---

## 2. Functional Requirements (The "What")

- **R1. Activity shows an Agents Tokens weekly chart.** It sits directly after the Agents Tokens heatmap. Each week is one bar whose height is that week's combined tokens. The bar is stacked by agent, one color per agent. The agent with the most tokens in the charted period sits at the bottom, and the order is the same in every week. A week without tokens has no bar. A scale label shows the token amount of the tallest week.
  - **Acceptance Criteria:**
    - [x] Given a vault with tokens from two agents, when the reader opens Analytics, then **Agents Tokens weekly** appears directly after **Agents Tokens**.
    - [x] Given two agents used tokens in the same week, when the reader looks at that week, then its bar has one colored part per agent, sized by that agent's tokens.
    - [x] Given a week has no tokens, when the reader looks at that week, then no bar is drawn there.

- **R2. Weeks line up with the heatmaps.** The chart covers the same 18 months and the same Sunday-to-Saturday weeks as the heatmaps. Each bar sits directly below its heatmap week column and has the same width. The month labels match. The current week holds the days so far.
  - **Acceptance Criteria:**
    - [x] Given both charts are visible, when the reader follows a week column straight down from the Agents Tokens heatmap, then it meets the bar of the same week.
    - [x] Given a narrow window, when the charts shrink or scroll, then the week columns still line up.
    - [x] Given tokens on a Saturday and on the next day, when the reader looks at the chart, then they are in two neighboring weeks.

- **R3. The reader can tell which agent is which and read exact weeks.** A legend names every agent in the chart with its color and its token total for the charted period, largest first. Agent names match the Tokens hint. Hovering anywhere in a week with tokens shows the week's first and last day, the combined total, and one line per agent with tokens that week, largest first. Amounts use the compact form (`1.2M`). Colors stay readable in light and dark themes.
  - **Acceptance Criteria:**
    - [x] Given the chart is visible, when the reader reads the legend, then each agent has a color, a name, and a compact total, largest first.
    - [x] Given a week with tokens from two agents, when the reader hovers that week, then the tooltip shows the week's dates, the total, and both agents' amounts.
    - [x] Given the reader switches the theme, when they look at the chart, then agents stay distinguishable and match the legend.

- **R4. The chart appears under the same conditions as the Agents Tokens heatmap.** Both are shown or both are absent.
  - **Acceptance Criteria:**
    - [x] Given a vault with tokens on at least one day, when the reader opens Analytics, then both charts are shown.
    - [x] Given a vault with no tokens, when the reader opens Analytics, then neither is shown.

- **R5. The UI reference and the changelog describe the chart.** A session's tokens still land on the UTC day of its last activity, so they land in the week of that day.
  - **Acceptance Criteria:**
    - [x] Given a reader looks up Analytics in the UI reference, when they read the Activity section, then it describes the weekly chart, its week boundaries, and when it is hidden.

---

## 3. Scope and Boundaries

### In-Scope

- The Agents Tokens weekly chart with its legend, scale label, and tooltips.
- Documentation and changelog.

### Out-of-Scope

- Configurable week start and timezone (#470).
- Changing which day a session's tokens belong to (#459).
- Rolling 7-day and 30-day per-agent views (#322).
- Capturing tokens for agents that do not report them yet (#326–#331).
- Filtering, zooming, or switching agents on and off.
- The same chart on Home or project pages.
