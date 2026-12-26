# Functional Specification: Tokens per agent in the Tokens hint, and a tokens heatmap on Activity

- **Roadmap Item:** GitHub issue #458 — show which agent spent tokens and when. Per-agent counts and shares from #322; rolling 7-day / 30-day views stay on #322.
- **Status:** Approved
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

Home and Analytics show one Tokens total. The "?" hint on that card lists session coverage per agent, not how many tokens each agent used. Analytics → Activity charts sessions, wiki lookups, and page reads by day, but not tokens.

The reader cannot tell which agent harness spent the tokens, or on which days usage peaked.

Desired outcome: the Tokens hint names each measured agent's token amount and share of the headline total, and Activity shows a tokens-per-day heatmap when token data exists.

Success: a reader can answer "which agent spent this?" from the hint, and "when were tokens spent?" from Activity, without leaving the site. The headline total stays the prominent number.

---

## 2. Functional Requirements (The "What")

- **R1. The Tokens hint shows amount and share for each agent with measured sessions.** This applies on Home and on Analytics. Agent lines are ordered largest token amount first. Each line keeps the existing session coverage (`measured/known`) and the "since" date when coverage is incomplete. Amounts use the same compact form as the headline (`4.1B`, `900.0M`). Shares are a percent of the headline total. Displayed shares may round; the unrounded amounts add up to the headline. Cache reads stay in the sum, as they do today.
  - **Acceptance Criteria:**
    - [ ] Given a vault whose measured sessions come from two agents, when the reader opens the Tokens "?" hint on Home, then each measured agent line shows compact token amount, share of the total, and session coverage, largest amount first.
    - [ ] Given the same vault, when the reader opens the Tokens "?" hint on Analytics, then the hint shows the same agent lines as Home.
    - [ ] Given the same vault, when the reader adds the unrounded per-agent amounts, then they equal the headline Tokens total.

- **R2. The Tokens hint stays the same after the page refreshes the card.** Opening Home or Analytics may refresh Tokens from newer usage. After that refresh, the hint still shows the per-agent amount and share lines, the other-agents coverage line, and the "Cumulative billed throughput" line.
  - **Acceptance Criteria:**
    - [ ] Given the Tokens hint is visible on a built page, when the page finishes loading and refreshes the Tokens card, then the hint text matches what the built page first showed, including "Cumulative billed throughput".

- **R3. Analytics → Activity shows an Agents Tokens heatmap when token data exists.** The chart sits directly after Agents Activity. Each day is the combined token total for that UTC day. Hovering a day shows the date and that day's compact token total. The hover text does not list a per-agent split. The totals line under the chart uses compact token numbers. The heatmap is omitted when there is no token data, the same way the page-read heatmaps are omitted when they have no signal.
  - **Acceptance Criteria:**
    - [ ] Given a vault with measured tokens on at least one day, when the reader opens Analytics, then Activity shows **Agents Tokens** directly after **Agents Activity**.
    - [ ] Given a vault with no measured tokens, when the reader opens Analytics, then Activity does not show an Agents Tokens heatmap.
    - [ ] Given the Agents Tokens heatmap is visible, when the reader hovers a day with tokens, then the tooltip shows that day's compact token total and does not list agents.

- **R4. Every Activity heatmap names the right unit, and token values stay compact.** Session cells speak in sessions, lookup cells in calls, page-read cells in reads, and token cells in tokens. Token tooltips and totals use compact numbers, not raw integers.
  - **Acceptance Criteria:**
    - [ ] Given Analytics Activity is visible, when the reader hovers a cell on Agents Activity, Wiki MCP calls, Session-page reads, Doc-page reads, or Agents Tokens, then the tooltip unit matches that chart.
    - [ ] Given the Agents Tokens heatmap is visible, when the reader reads a day tooltip or the totals line, then token values appear in compact form (`1.2M`), not as a raw integer.

- **R5. Readers are told how a token day is chosen.** Today a session's tokens all land on the UTC day of its last activity. Agents Activity uses the session date. A long session can therefore appear on different days in the two charts. The Agents Tokens heatmap caption and the Analytics docs both state this rule. Exact spend timestamps and spreading tokens across a session lifetime belong to #459.
  - **Acceptance Criteria:**
    - [ ] Given the Agents Tokens heatmap is visible, when the reader reads the chart caption, then it says that a session's tokens land on the UTC day of last activity, which can differ from the session date used by Agents Activity.
    - [ ] Given a reader looks up Analytics in the UI reference, when they read the Activity section, then the same last-activity day rule is stated.

---

## 3. Scope and Boundaries

### In-Scope

- Per-agent token amounts and shares in the Tokens "?" hint on Home and Analytics, largest first, with existing coverage kept.
- Hint text that stays the same after the Tokens card refreshes, including the throughput line.
- An Agents Tokens heatmap on Analytics → Activity when token data exists.
- Correct units on every Activity heatmap tooltip; compact token values on the tokens heatmap.
- Last-activity UTC day rule on the heatmap caption and in the Analytics UI docs.
- Changelog entry for the user-visible change.
- Follow-up #459 owns exact spend timestamps, or even spread across a session lifetime, including migration.

### Out-of-Scope

- Capturing tokens for agents that do not report them yet (#326–#331).
- Rolling 7-day / 30-day per-agent views (#322).
- USD cost estimates.
- One heatmap per agent, or a stacked per-agent bar chart.
- Per-agent split on a day's heatmap tooltip.
- Changing how a session's tokens are assigned to a day (exact timestamps or even lifetime spread). That work is #459 and assumes a migration.
- Changing how tokens are collected, stored, or migrated for this ticket.
