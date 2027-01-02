---
title: "UI reference"
type: navigation
docs_shell: true
---

# UI reference

Every screen on the compiled site (`llmwiki build` → `site/`), what it shows, and how to reach it. The site is plain files — open `site/index.html` in a browser, or publish `site/` to any static host.

---

## Top navigation

Every page in the site carries the same header nav. Keyboard: `⌘K` opens the command palette from any page.

| # | Label | URL | Surfaces |
|---|---|---|---|
| 1 | **Home** | `/index.html` | alerts + **Metrics** + pipeline table + ops timestamps + recent raw docs + collapsible Automation/backlog/commands |
| 2 | **Raw** | `/raw.html` | Documents sidebar (logical docs + quick filter) + unified reader for `raw/docs/` |
| — | **Candidates** | `/candidates.html` | pending stubs under `wiki/candidates/` plus Possible duplicate pages (#365), per-row Decision controls, and an Apply that assembles the `candidates apply` command + JSON batch for the rows you decided |
| 3 | **Graph** | `/graph.html` | interactive force-directed knowledge graph (vis-network) |
| — | **Topics** | `/topics/index.html` | every topic grouped into curated entities, curated concepts and derived topics, counted per section and ordered by reach within each |
| 4 | **Projects** | `/projects/index.html` | filterable card grid of every project + freshness badge |
| 5 | **Sessions** | `/sessions/index.html` | sortable table of every session, agent badge, project, model, tool-call count |
| 6 | **Analytics** | `/analytics.html` | activity heatmaps, wiki usage, recent activity, project grid |
| 7 | **Models** | `/models/index.html` | structured model-profile cards (provider, pricing, benchmarks) |
| 8 | **Docs** | `/docs/index.html` | editorial docs hub — tutorials, references, deployment guides |
| 9 | **Prototypes** | `/prototypes/index.html` | review-ready UI states (page-shell, article-anatomy, …) for UX iteration |
| — | **Search** | `⌘K` | command palette — wiki-page matches and site pages, in two groups |
| — | **Theme toggle** | button on the right | light / dark (persists via `localStorage.theme`) |

Mobile: the six middle links collapse into a bottom-nav below 768 px; Search + Theme stay in the top bar.

---

## Home

URL: `/index.html`

Queue-first landing page. Layout:

1. **Problems banner** — one red banner (`#llmwiki-problems`, `role="alert"`) at the top of **Home alerts** when anything needs attention (#374): schedule overdue, setup outdated, last sync/synth/build/run failure, and lint errors (same `[error]` gate as before). Hidden when clean; re-checked every minute while the page is open. Entries use `outcomes` in `llmwiki-state.json` (updated on full pipeline runs; browser refresh picks up changes without rebuild).
2. **Metrics** — four cards in order: **Tokens**, **Last 7 days avg** (`s/day`, sub-line `t/day · t/s`), **Knowledge** (topic-graph **Entities · Concepts · Other**), **Payoff / page**; title links to [Analytics](#analytics). The **Tokens** **i** hint lists each measured agent as compact amount, integer share of the headline, and `measured/known` session coverage, largest amount first (`Claude Code: 4.1B tokens (82%), 120/150 sessions`). Incomplete coverage keeps a `(since …)` date. After Tokens refresh from newer usage, the hint still shows those lines plus **Cumulative billed throughput**. The **Last 7 days avg** hint says a session’s tokens land on the UTC day of its last activity, which can differ from the session date used for `s/day`.
3. **Pipeline state** — **Eligible sources** table (`#llmwiki-state-widget`): column widths **23% / 17% / 14% / 17% / 14% / 17%**; **Queryable** / **In site** with floating **i** hints; **Other** row **In site** = Total HTML minus summed attributed rows; each agent row shows its import freshness under the badge (`imported 2 hrs ago`, `stale · lag 9 days`, `error: can't read store`, `; disabled`; from `sync.adapters`, #422); **Last sync**, **Last synth**, **Last build** in the **Total** footer. **Operations** list (Oldest pending, Last queue run, **Synth estimate updated**). **Recent raw documents**, then **collapse sections**: **Automation** (**Maintain** refreshes the site once after summarization), not-synthesized sessions/docs, **Commands**, estimate warnings, **Linter output** (full report from `ops.last_lint_report` after any lint run).
4. **Recent raw documents** — newest `raw/docs/` entries with title + inline source meta (compact rows).

Pipeline state and **Knowledge** metrics come from the vault's state snapshot and built topic graph (see [`state-persistence.md`](state-persistence.md)): the **Knowledge** card matches [Topics](#topics) (**Entities · Concepts · Other**), the pending review line under **Pipeline state** links to [Candidates](#candidates), and full session/usage breakdowns live on [Analytics](#analytics).

---

## Raw

URL: `/raw.html` (document pages under `/documents/…`)

Browsable surface for everything under `raw/docs/` (wiki-add / imported documents). The Documents sidebar mounts on Raw, on Home when it shows documents, and on each document page — one shared tree from `documents-tree.js`, not a per-page rebuild.

**Logical documents.** Within each folder, files that share a base slug (`runbook.md` or `runbook-01.md` … `runbook-NN.md`) are one document. The sidebar lists each once under a cleaned readable title (no `(part i/N…)` suffix). Folder nesting stays — project folders from `llmwiki add --project` and per-document folders alike — but a project folder is only a container: two different base slugs under the same folder stay two entries, not one merged page.

**Unified reader.** Opening a sidebar or search hit lands on one canonical HTML page that assembles every part in order, with in-page `#part-NN` section anchors and without repeated part-title / breadcrumb chrome. Single-file docs still render as one complete page. Old bookmarks to a per-part path (`…/<slug>-02.html`) keep working as stub pages that redirect to the unified URL at the matching section.

**Download .md.** Each document page has a button above the text that links to the original file under `raw/docs/` in the vault. A document stored as numbered files gets one button per file: **Download part 1 .md**, **Download part 2 .md**, and so on.

- The button works only when the site is opened from disk. Right-click it and choose "Copy link address" to get the original's address. Some browsers open the file instead of saving it.
- There is no button when the page comes from a web server, or when the site is built outside the vault.

**Quick filter.** The sidebar has a filter input above the tree. Matching is case-insensitive: titles that **start with** the query appear first, then titles that only **contain** it; every ancestor folder of a match stays visible so place-in-folder stays clear; non-matching sibling branches hide. Matching substrings in document labels are highlighted; when nothing matches, the empty copy is **No documents match**. Titles and “one document vs many parts” agree with Ctrl+K’s `type:document` hits — both surfaces serialize the same build-time logical-document catalog (see [reader-api.md](reader-api.md)).

The site is only static files under `site/` — there is no separate hosted reader HTTP API. Opening those files from disk (`file://…/site/raw.html`) or via any local static file server behaves the same for Documents + Ctrl+K because the tree and search payloads also ship as `.js` sidecars (`documents-tree.js`, `search-index.js`); browsers block `fetch()` of sibling `.json` from `file://`, so the pages load `window.llmwikiData[…]` from the sidecars instead.

---

## Candidates

URL: `/candidates.html`

The review gate for pending stubs under `wiki/candidates/` (#97) and for **Possible duplicate pages** — live entity/concept/project pairs that vocabulary folding treats as one topic (#365). Stub tables — **Entities (pending)** and **Concepts (pending)** — each have **Name** (title, slug and age), **Description**, and **Decision**. The duplicate section always ships (count may be zero) with both titles, kinds, session counts, a short description, and a Decision select.

**Name** (stubs) shows the title once, then a muted age line (`slug · age` only when the slug differs from the title). When the pending name near-matches one or more previously discarded subjects (#146), a muted **Prior dismissals:** list follows — each item `"<DismissedName>" — <reason>`. An empty recorded reason shows as `(discarded without explanation)`. Rows `llmwiki remove` recorded for pages it archived (reason `archived by remove: last citing source removed`) can surface here too, next to reviewer-written reasons. The list is computed at build time from `wiki/archive/candidates/dismissals.json` (same near-match rule as `candidates list`); the browser does not re-match. Merges are not treated as dismissals for this list.

**Decision** on stub rows: *Promote*, *Flip and promote*, *Merge into…*, *Discard*, and — when the row has prior dismissals — *Discard with prior reason* (reuses the best match’s reason without retyping; still maps to a normal `discard` in the apply batch). *Merge into…* and *Discard* reveal the field that action needs; *Discard with prior reason* only reveals the optional redirect field. On duplicate-pair rows: *Merge A into B*, *Merge B into A*, *Keep distinct*, or leave undecided (maps to `merge-pages` / `keep-distinct` in the apply batch). Every row starts at **No decision** and stays there until you choose — deciding is browser state, so nothing runs and nothing is sent.

**Apply** sits in a bar above the tables that stays pinned under the site nav while you scroll, so it is in reach from any row. It assembles the stub and duplicate-page rows you decided — and only those — into the command to run and the JSON batch to pipe into it, shown directly below the bar with **Copy command** and **Copy JSON**:

```bash
llmwiki candidates apply --vault <vault> --actions -
```

*Merge into…* (stubs) reveals a **filterable dropdown** of every page `merge --into` resolves for that table — the trusted pages under `wiki/<kind>/` first, then the same-table pending stubs. Press the ▾ button or `↓` to browse the whole list without typing, type any part of a name to narrow it (case-insensitive substring), `↑` / `↓` to move, `Enter` to choose, `Esc` to close. The list is the closed set of valid targets: text naming no page is marked as you type, and a row holding one is named on the page instead of going into a batch that would fail at the CLI.

*Discard* reveals a **required reason**. That reason is stored in `wiki/archive/candidates/dismissals.json` with the archived stub (new discards do not write a sibling `*.reason.txt`), so a blank one throws the decision away — a row set to *Discard* with no reason is held back the same way an unresolved merge target is. Beside it, an optional **Redirect links to** field names an existing page: filled, the batch row carries `redirect` and links to the discarded name point at that page; left empty, they become plain text. `redirect` belongs to a discard, so a batch row carrying it on any other decision is refused before any row runs, and a redirect whose name another live page already answers to fails that row by name instead of quietly recording a second claim on it.

A row left at **No decision** is absent from the batch and stays pending, so a half-finished review can be applied and resumed. Apply refuses an empty batch; when a decided row is not yet executable it names the row, marks the field and moves focus to it, and emits nothing until you finish it. `llmwiki candidates apply` rebuilds `site/` after a successful batch, so reload the page (or reopen the file) to see the remaining queue. Pass `--no-rebuild` if you are applying several batches and will `llmwiki build` once at the end. One-off CLI actions and `/wiki-candidates` do the same wiki work; only `apply` rebuilds.

| Action | Effect |
|---|---|
| **promote** | Move into trusted `wiki/entities/` or `wiki/concepts/`; `status: reviewed` |
| **flip-promote** | Wrong kind → promote into the opposite trusted folder and rewrite `type:` (do not hand-`mv` stubs between candidate folders) |
| **discard** | Archive under `wiki/archive/candidates/`; links to it become plain text, or point at the *Redirect links to* page |
| **merge** | Fold a stub into another page of the same kind, then archive the stub |
| **merge-pages** | Fold one live curated/project page into another (#365); survivor keeps its kind |
| **keep-distinct** | Record the live pair as distinct so it stops resurfacing on this page / lint / doctor (#365) |

---

## Projects index

URL: `/projects/index.html`

Grid view of every project. Each card shows:

- Project name + slug
- Session count (main + sub-agent)
- Token total for the project
- Freshness badge (days since last session)
- Topic chips (from frontmatter `topics: []`)
- Agent badges (Claude / Codex / Copilot / Cursor / Gemini)

Clicking a card navigates to `/projects/<slug>.html` — the project detail page.

### Project detail (`/projects/<slug>.html`)

- Hero — display name plus a `Project` kind chip, `slug`, `created`, `updated`, main-session and sub-agent counts. The chip is the same one a [topic page](#topic-pages) carries, shown here because a project topic routes to this page instead, so the reader sees the kind either way. The two dates are the earliest and latest `date` across the project's own sessions, recomputed every build: project stubs carry no date of their own, so nothing is hand-maintained, and a project whose sessions all lack a date shows neither.
- Project summary (auto-synthesised from sessions)
- **Download .md** — links to the original `wiki/projects/<slug>.md` in the vault, above the heatmap. Absent when the project has no wiki page, or when that page still holds only the auto-generated stub note. It follows the [same rules as on document pages](#raw): opened from disk only, no button on a web server or for a site built outside the vault.
- **Connected topics** — the topics this project co-occurs with, immediately above the session tables. Same list shape as on a [topic page](#topic-pages) (topic name · shared-session count), and each entry routes exactly as it does everywhere else: `../topics/<slug>.html` normally, `../projects/<slug>.html` for a neighbour that is itself a project. The whole section is omitted — heading included — when the project's topic node has no connections, or when the vault has too few topics for the topic graph to be used at all.
- Sorted session table (date desc)
- Per-project **Agents Sessions** heatmap
- Linked entities + concepts that appear across sessions
- Tool-call distribution bar chart

---

## Sessions index

URL: `/sessions/index.html`

Sortable table across every project. Default sort: date desc.

**Columns:** Session · Agent · Project · Date · Cwd · Model · Msgs · Tools.

**Filter bar at top:** Project · Agent · Model · date range · slug substring (Clear resets; selections persist in `sessionStorage` for the tab).

**Activity timeline** above the filter bar — SVG sparkline of sessions/day across the calendar span. Hover, focus, or click a bar to show that day's date and count in the label (native tooltip too).

Clicking a row navigates to `/sessions/<project>/<slug>.html`.

### Session detail (`/sessions/<project>/<slug>.html`)

- **Frontmatter block** — model, date, token counts, tool-call summary
- **Summary** — auto-synthesised 2–4 sentence abstract
- **Key claims** — bullet list
- **Key quotes** — blockquote pulls
- **Conversation** — full transcript, tool outputs collapsible (auto- expand on long blocks)
- **Connections** — `[[wikilinks]]` out to entities, concepts, related sessions
- **Related** — top-3 similarity matches (from heading/body n-gram)
- **Download .md** — nested `sources/<project>/<stem>.md` for AI-agent consumption

---

## Models

URL: `/models/index.html`

Structured info cards for each AI model (per `llmwiki/schema.py :: ModelProfile`):

- Provider · release date · license
- Context window · max output
- Modalities (text / vision / audio)
- Pricing per 1 M tokens (input, cached_input, cache_write, output)
- Benchmark scores (GPQA Diamond, SWE-bench, MMLU, LiveCodeBench, etc.)

---

## Graph

URL: `/graph.html`

Interactive force-directed knowledge graph. Details in [`reference/reader-api.md`](reader-api.md) under the graph section.

**What works:**

- Pan / zoom (mouse / trackpad)
- Click a node → focuses its 1-hop neighbourhood; in topic mode it also opens the side panel, in page mode it opens the node's compiled page in a new tab
- Double-click a node → opens its page in a new tab — the [topic page](#topic-pages), or the project page for a topic that routes to one. Double-click is the only gesture that opens a new tab: the side panel's `Open page →`, its session links, and the right-click menu's **Open** all navigate in the current tab like every other link in the site
- Search input in the top-right → highlights matching nodes, dims the rest
- Orphan highlighting — nodes with zero inbound links get a red border
- Cluster toggle — group nodes by kind (the `wiki/` folder behind each topic)
- Stats overlay (bottom-right) — total pages, edges, orphans, avg connections, top-5 hubs
- Dark / light theme mirrors the main site

**Node colours.** One colour per kind, at equal saturation — a topic no wiki page describes is a normal citizen of the map, not a faded placeholder. The legend renders one swatch per kind actually present in the graph, so a vault with no syntheses advertises no synthesis swatch.

| Kind | Colour | |
|---|---|---|
| Sources | violet | `#7c3aed` |
| Entities | blue | `#2563eb` |
| Concepts | green | `#059669` |
| Syntheses | amber | `#d97706` |
| Projects | magenta | `#db2777` |
| Other (no wiki page describes the topic) | lime | `#65a30d` |

Red is deliberately not a kind colour: the map already spends it on two states — the orphan border and a live search match — and a kind sharing it would read as an error.

**Side panel** (topic mode, single click) — topic name, `Sessions`, `Connected topics`, then the same identity facts the topic page carries: `Kind`, `Active`, `Reviewed`. `Kind` always renders, reading `Unclassified topic` when no wiki page describes the node; the two date rows are omitted when the node lacks the field, so a topic with no dates shows the counts and the kind rather than empty rows. `Open page →` follows, then the top connections and the bridging sessions.

**Built-in assets:** every `graph.html` ships with sibling `graph-viewer.js` and `vis-network.min.js` (pinned **9.1.9**, vendored at build time and included in the installed package). The canvas works from the built static site over HTTP, `file://`, or fully offline — no unpkg fetch and no manual host step for vis-network. **Offline fallback:** if either companion script is missing or fails to load, the page shows an inline notice (`#offline-notice`) via script-tag `onerror`, a post-load watchdog when `graph-viewer.js` never runs, and a `typeof vis` check inside the viewer when the library alone is missing — not a blank canvas.

---

## Topic pages

URLs: `/topics/<slug>.html`, `/topics/index.html`

Two things make a **topic**. A name sessions cited: a `[[wikilink]]` target found in `wiki/sources/*.md`, with spelling variants clustered into one canonical name. Or — since #248 — a curated page that describes one: every page under `wiki/entities/` and `wiki/concepts/` becomes a topic whether or not any session cites it, so promoting a candidate always produces something a reader can open. A topic is therefore not the same thing as a wiki page in either direction: a derived topic renders whether or not any page under `wiki/` describes it — an un-promoted candidate, or a name a reviewer declined, keeps its page indefinitely — while every curated entity and concept gets one regardless of reach. Two page sets stay out: `wiki/archive/` (cold storage is never published) and `_`-prefixed folder-context stubs such as `wiki/entities/_context.md`, which exist only to orient an assistant.

**One topic gets no page: the one with nothing to show.** A topic is skipped when it has *no connected topics* **and** *no content of its own* — no edge in the co-occurrence graph, and nothing left of its backing page once the title, `## Connections`, `## Sessions` and `## Sources` are removed (a topic no page backs has no content of its own either). The page would carry a name, `No connected topics.` and an empty evidence list, which helps neither a reader nor an agent. Both halves are required: a reviewed page nobody co-cites still shows what it records, and a page recording nothing still shows the neighbourhood it sits in. The skip is computed once, over the node list the whole build reads, so a skipped topic has no page, no `⌘K` entry, no row or count on `/topics/index.html`, and no node in the graph — and its wiki page stays searchable in the Wiki result group with no link on the row (its corpus `url` is `null`), because the assistant still reads it. Reach topics by double-clicking a node in the [Graph](#graph), from `⌘K` (`type:topic`), from the **Topics** nav entry, or from the Connected topics list on any other topic or project page.

`/topics/index.html` lists every topic in three sections, in this order — **Entities**, **Concepts**, **Other topics** — each heading carrying that section's count. Rows keep today's reach ordering (session count, then link count) *within* each section, and a curated row carries the same kind chip the topic page's identity line shows, so a reviewed page is distinguishable from a name sessions happened to mention. An empty section renders its heading and `No topics in this group.` rather than disappearing. There are no filter or sort controls.

Three numbers are easy to conflate here. They gate different things, and only the first is configurable per vault:

| Constant | Value | Gates | Per-vault? |
|---|---|---|---|
| `DEFAULT_MIN_REFS` (`llmwiki/vault_settings.py`) | 3 | how many pages must cite a name before harvest materialises a candidate stub, and before `link_integrity` calls an unresolved link a defect | **yes** — via `llmwiki.json` |
| `min_sessions` (`llmwiki/topics.py`) | 2 | how many sessions must mention a *derived* name before it becomes a graph node | no |
| `_TOPIC_GRAPH_MIN_NODES` (`llmwiki/build.py`) | 5 | whether `graph.html` renders the topic graph at all, or falls back to the page graph | no |

A curated entity or concept page is exempt from `min_sessions`: it is seeded as a node with whatever session count it has, including zero (#248). And topic *pages* no longer follow the third number — `build` writes `topics/<slug>.html` whenever the graph carries a curated-backed node, so a vault too small for the topic viewer still gets pages for its entities and concepts while `graph.html` falls back to the page graph. The `⌘K` index carries exactly the topic pages that build wrote — which, since a vault can hold a curated page with neither content nor connections, can be fewer than the vault's curated pages.

### Layout

The title, then an **identity line** of ` · `-separated parts in this order — each date part dropped entirely when its source is absent, never filled with a placeholder:

`Entity` chip · `Active 2026-01-09 – 2026-07-30` · `Reviewed 2026-08-01` · `7 connected topics` · `12 sessions` · `<slug>`

The kind chip names the singular kind — Entity, Concept, Project, Synthesis, Source — or `Unclassified topic` when no wiki page describes it. The chip is never dropped: the absence of a backing page is itself a fact, and a missing chip would leave a reader unable to tell an unclassified topic from a page that failed to render one. Below the identity line:

- **Also tagged as** — the alternative spellings sessions used before clustering merged them under this name.
- **Download .md** — links to the original wiki page in the vault. Absent when no page backs the topic. It follows the [same rules as on document pages](#raw): opened from disk only, no button on a web server or for a site built outside the vault.
- **Page content** — the backing wiki page's body (see below). Absent when no page backs the topic or the page records nothing.
- **Connected topics** — topics sharing at least one session, strongest first, each with its shared-session count. Renders `No connected topics.` rather than disappearing.
- **Sessions** — every session mentioning the topic, linked to its compiled session page; a session with no compiled page is listed as text marked `(no page)`.

### Where each fact comes from

This is the distinction to keep straight: **sessions supply reach and activity, the topic's own wiki page supplies kind, review date and content.** Neither substitutes for the other, and neither is invented.

| On the page | Comes from | Present when |
|---|---|---|
| `Active <first> – <last>` | the `date` frontmatter of the sessions that mention the topic — oldest to newest, collapsing to one date when they agree | at least one such session carries a date |
| `N sessions` + the Sources list (Sessions / Documents) | the same set of evidence pages from the graph, partitioned by compiled URL | always |
| `N connected topics` + the Connected topics list | co-occurrence: two topics share an edge when a session mentions both | always (the count can be `0`) |
| Kind chip | the `wiki/` folder holding the page that backs the topic — `entities/` → Entity, `concepts/` → Concept, and so on. The folder is the only kind signal the schema carries; frontmatter `type` is not consulted | always — `Unclassified topic` when no page's slug or title matches the topic's canonical spelling or one of its aliases |
| `Reviewed <date>` | that page's `last_updated` frontmatter | the page records one |
| Page content | that page's body | the page has a body left after the omissions below |

A topic with no backing page therefore shows no review date and no content, and its chip reads `Unclassified topic` — and one whose page omits `last_updated` shows no review date even while sessions supply activity dates.

### Page content

The topic page is the only browsable surface for entity and concept pages, so it renders their content above the link lists. What survives is everything after the page's own leading `# H1`, minus `## Connections`, `## Sessions`, and `## Sources` — the topic page renders Connected topics and a collapsible Sources evidence list (Sessions vs Documents) itself from the graph, so the page's hand-written versions would only duplicate them.

- **Heading-agnostic.** Nothing is keyed to `## Key Facts`; a renamed, reordered, or newly added section reaches the reader as written, as does introductory prose sitting above the first heading.
- **No empty sections.** A heading with nothing under it is dropped rather than rendered as a bare heading — innermost first, so a `##` whose only child `###` was itself empty goes too.
- **`[[wikilinks]]` resolve.** A target naming a topic links to wherever that topic resolved (its topic page, or the project page a project topic routes to); a target naming a session with a compiled page links to it; anything else degrades to the plain text it wrapped rather than a dead link. Code spans and fenced blocks are left exactly as written — a page documenting wikilink syntax keeps its example.

### Project topics route to the project page

A topic backed by a page under `wiki/projects/` links to `/projects/<slug>.html` — the full [project detail page](#project-detail-projectsslughtml) with its heatmap, session cards and charts — rather than to a thin topic page. The rewrite is applied once at build time and every surface honours it: the map's double-click target, the search index entry, Connected topics lists on topic pages and on project pages, `topics/index.html`, and `[[wikilinks]]` cited inside page content.

The match itself identifies which project it is, so an alias spelling routes as correctly as the canonical one. The rewrite is skipped when the build wrote no page for that project: `wiki/projects/` is seeded from stubs while `site/projects/` comes from session groups, so a project page with no recorded sessions keeps its ordinary topic page rather than being handed a link that 404s.

The `type:` vocabulary on the backing wiki page, and the origin of every frontmatter field, is [Page kinds](page-kinds.md).

---

## Docs hub

URL: `/docs/index.html`

The editorial entry point — you're reading a page compiled from the same pipeline. Covered in detail by [`tutorials/01-installation.md`](../tutorials/01-installation.md) onward. See also [`style-guide.md`](../style-guide.md).

---

## Prototypes hub

URL: `/prototypes/index.html`

Review-ready UI states for UX iteration **before** larger UI changes touch the live templates. Six states:

| Slug | What's shown |
|---|---|
| `page-shell` | layout skeleton — nav + footer + breadcrumb, empty content slot |
| `article-anatomy` | annotated session page with orange callouts on every slot (frontmatter, summary, transcript, connections, related) |
| `drawer-browse` | faceted project-browse drawer open (by project / lifecycle / cache_tier) |
| `search-results` | command palette mid-query, 10+ results |
| `empty-search` | no-match state with escape-hatch links |
| `references-rail` | article with sticky right-hand `## Connections` rail |

Every prototype carries a **4 px `#7C3AED` top stripe** and a "Prototype — not a live page" meta block so reviewers never confuse them with real pages.

---

## Recent

URL: `/recent.html`

Newest raw documents first, one row per logical document — the same base-slug grouping as Raw / search (#305). Chunked docs (`<slug>-01.md` … `<slug>-NN.md` in one folder) collapse into a single row with a part count. Each row shows title, date, and origin source, and links to that document’s unified reader page.

---

## Analytics

URL: `/analytics.html`

Session analytics plus usage-led wiki value (#52). The page opens with a hero line (main sessions · sub-agent runs · projects), then the same **four-card primary row as Home**, then a **second row** of token/MCP cards. The **Tokens** **i** hint matches Home: per-agent compact amounts, integer shares of the headline, and session coverage. Below that, sections appear in this order:

1. **Activity** — charts of the last ~18 months. Days and Sunday-to-Saturday weeks are in UTC. Heatmap tooltips name the chart unit (`sessions`, `tokens`, `calls`, `reads`).
   - **Agents Sessions** — heatmap of session counts by session date.
   - **Agents Tokens** — heatmap of combined daily tokens, in compact numbers. A session’s tokens land on the UTC day of last activity, which can differ from the date used by **Agents Sessions**. Hidden when no day has tokens.
   - **Agents Tokens weekly** — one bar per week, stacked by agent, under the same week column as in the heatmaps. Weeks run Sunday to Saturday; the current week holds the days so far. The label at the top is the tallest week. The legend gives each agent’s color and total for the period. Hovering a week shows its dates, total, and per-agent amounts. It is hidden together with **Agents Tokens**.
   - **Wiki MCP calls** — heatmap of MCP tool calls.
   - **Session-page reads** and **Doc-page reads** — heatmaps split from `wiki_read_page` hits. Each is hidden when telemetry has no such reads.
2. **Recent activity** — last entries from `wiki/log.md` (including producer breakdown lines such as `Processed: 2 Claude · 1 Cursor`).
3. **Projects** — filterable card grid (session counts, date range, topic chips) linking to per-project detail pages.
4. **LLM-Wiki MCP usage** — merged value block and MCP table in one section (MCP telemetry only, not `file://` browsing): retrievals · writes · answer rate · searches opened · payoff-per-page · distinct attributed projects; optional synthesis cost line; sessions vs documents corpus/read mix; top-earning pages; **Dead stock** as a shared count-badge collapsible listing every unread synthesized source (`collapse_section`); per-tool calls, items returned, and zero-hit rate. The live surface is six tools (#196); retired names in historical logs are folded into canonical rows at aggregation time — see [mcp.md](mcp.md). **Searches opened** is the share of searches with results that led to opening one of the pages they listed (#390). A search counts once. Searches recorded before this figure existed are left out. Reading a long page in parts, or paging through one search, counts as one retrieval and one page read; **Wiki MCP calls** and the per-tool calls count every part.

There is no daily bar chart — daily trends are read from the heatmaps. Durable counts and series are described in [`reference/state-persistence.md`](state-persistence.md).

---

## Command palette (⌘K)

Press `⌘K` (or `Ctrl+K` on Linux/Windows) from any page.

- Results arrive in two groups, **Wiki** first and **Site** second, each with a heading and its result count. Both groups always render: a group with nothing to show keeps its heading and states that it found nothing, so "the wiki has no such page" stays distinguishable from "search is broken" (#248).
- The **Wiki** group runs the same algorithm as `wiki_search` `mode=match` over the same corpus (see [mcp.md](mcp.md)): a literal, case-insensitive substring, no scoring. A page matches by name — its title or its vault-relative path — or by any body line containing the term; name matches come first, then body-only matches, each sorted by path. These semantics replaced the palette's earlier fuzzy scoring for wiki results, so a query of several words that appears nowhere as a literal string returns nothing rather than a best guess; matching what an assistant answers means matching it exactly.
- A Wiki row shows the page's frontmatter `type` as its badge (`wiki` when the page declares none), its title (its path when it has none), its path, and its first 2 matching lines with line numbers. A collapsed row takes at most 4 lines.
- When more lines match, `+N lines` appears at the right end of the path line, in both groups. Click it, or reach it with `Tab` and press `Enter` or `Space`, to show the other lines in place (#390). `Show less` folds them again. It never opens the page, and changing the search text collapses every row.
- `source` rows keep their place in the match order but render muted, so curated pages and Site rows stay easy to scan among many session summaries (#393).
- The shown part of a long matching line starts close to the first hit, so the highlight stays visible.
- A wiki page the site has no reader page for — `wiki/overview.md`, `wiki/log.md`, `candidates/`, `syntheses/`, `categories/` — is still listed and can be expanded, but it is **not** clickable, and `↑ / ↓` step over it. That keeps the assistant's full coverage without offering dead ends.
- Every occurrence of the searched term is highlighted in a result's title, its path and its matching lines — in the Site group's rows too, which show their matching body lines the same way, so a session or document that matched only in its body still shows the hit (#393) — so a row shows at a glance why it matched. Case is folded when matching and the page's own casing is kept in what you read; a term matching in the path but not the body is marked there. Highlighting is presentation only: it never changes which results come back or their order. When a matching wiki summary and a matching raw session or document both open the same reader URL, the Wiki row is shown once and the duplicate Site row is suppressed; the Site row remains available when only the raw content matches.
- Caps are the assistant's: 200 pages and 200 matching lines per text search, after which the group appends a line saying matches were dropped. A capped group routinely reports *fewer* than 200 pages — the line cap trips first, and from then on only a name match can still admit a page. That is the search engine's own behaviour, mirrored deliberately rather than smoothed over.
- The **Site** group is everything the palette indexes that is not a wiki page — static pages, projects, sessions, documents, editorial docs, slash commands, and topic pages (`type: topic`) with their alias spellings (#50) — matched and ordered by the same rule. Document hits (`type: document`) are one entry per logical document (#305): cleaned title and canonical unified URL, never one row per chunk file. (Opening a matching section via `#part-NN` from search is not implemented yet — stubs and in-page anchors still support deep links from old part URLs.) An empty query browses the head of that index instead of searching; the Wiki group asks for a term instead.
- An empty Site query is only a 10-row browse preview. Any explicit query — text, a structured filter, or `sort:date` — may return up to 200 rows. A filter-only or sort-only query that exceeds that limit says exactly `Showing 200 of N matching results.`; short and common text still obeys the 200-page / 200-line matcher caps.
- The badge on each result reads its `kind` when the entry carries one and its `type` otherwise, so a topic result says `Entity`, `Concept`, `Project` … — or `Unclassified topic` — matching what the map and the topic page call it (#108). The underlying `type` is unchanged.
- Top result on Enter navigates.
- Shows facet chips: `Project`, `Entity type`, `Lifecycle`, `Confidence`, `Tags` — click a facet to filter.
- Footer shows the current mode (`flat` / `tree`) from `search-index.json._mode` and the deep-page ratio (see [`reference/cache-tiers.md`](cache-tiers.md) for the tree-mode heuristic).
- Keyboard: `↑ / ↓` navigate, `Enter` open, `Tab` to a row's `+N lines`, `Esc` close. Single-key page shortcuts are off while the palette is open.
- Filter by type: `type:topic` / `type:session` / `type:project` / `type:docs` / `type:document` / `type:slash` / `type:page`. `type:topic` still matches every topic result whatever its badge says — the badge reads `kind`, the filter reads `type`.
- The structured filters `type:` / `project:` / `model:` / `date:` / `tags:` / `sort:` narrow the **Site** group only: match mode has no equivalent, so honouring them as Wiki match filters would diverge from the assistant. While any of those Site filters is active, the Wiki group stays visible but shows **no rows** and explains that Wiki is hidden for that query (#305) — so `type:document eureka` is documents-only in Site, not a flood of `wiki/sources/…` part pages above it. Clear the Site filters (or use `kind:` for wiki frontmatter types) to search Wiki again. `kind:` is the one filter both groups honour when Wiki is searching — it is the frontmatter `type`, exactly as `wiki_search`'s own `kind` argument reads it.
- **Wiki findability for documents (#311).** New synth writes one `wiki/sources/` page per document. Vaults that still hold older `--part-N` source pages can list several Wiki rows for one logical doc until you run `llmwiki migrate whole-document-storage` (offline stitch + redirects/aliases; no mandatory mass re-synth) — see [cli.md](cli.md#whole-document-storage--merge-legacy-split-documents-311) and [UPGRADING.md](../UPGRADING.md). Site document hits (`type: document`) were already one entry per logical doc after #305.

---

## Search index + chunks

Two levels:

- `site/search-index.json` — ~7 KB meta index (projects, static pages, documents, docs, slash commands, **topics**) + chunk manifest + facet counts + mode badge.
- `site/search-chunks/<project>.json` — per-project session entries with `title`, `url`, `type`, `project`, `date`, `model`, `body`, `heading_max_depth`, `heading_count_by_depth`.
- `site/search-wiki-corpus.json` — the wiki corpus the palette's **Wiki** group searches (#248): every readable `.md` under `wiki/` except `archive/`, `_context.md` included because `wiki_search` scans it too and the two must not diverge. Files are visited in path order through the same safe reader as assistant search: symlinks cannot escape the wiki root, pages over 4 MiB are skipped, and the walk has a 50 MiB aggregate budget. Each retained entry is `{path, title, url, kind, text}` — `path` vault-relative as the assistant reports it, `kind` the lowercased frontmatter `type`, `text` the complete retained page (never a partial read), and `url` the reader page or `null` where the site has none.

Topic entries (`type: "topic"`) point at `topics/<slug>.html` — or at `projects/<slug>.html` for a topic that [routes to a project page](#project-topics-route-to-the-project-page); their `body` includes session count plus `also: …` aliases so a query using any non-canonical spelling still hits the right page, and their `kind` carries the human-readable singular label the palette badge shows (`Entity`, `Concept`, `Project`, … or `Unclassified topic`). `kind` is present on topic entries only. The same payloads ship as `.js` sidecars for `file://` (#20).

The wiki corpus is lazy — it is fetched on first `⌘K`, never on a page view — and `search-index.json` points at it through the **optional** `_wiki_corpus` manifest key. `_wiki_corpus_status` records whether the 50 MiB budget was reached and how many over-4-MiB pages were skipped; the palette shows that incompleteness instead of claiming a missing term occurs nowhere. Optional because a site built before #248 carries no such key: the viewer then reports the gap on the page and renders the Wiki group as broken rather than as silently empty, and it does the same when the payload itself fails to load.

The palette lazy-loads chunks as the query narrows. See [`reference/reader-api.md`](reader-api.md) for the stable shape.

---

## AI-consumable exports

Every session page links to a nested markdown copy for agents:

- `sources/<project>/<stem>.md` — raw session markdown (same as the page Download .md button)

Site-level exports AI agents should start with:

| URL | Purpose |
|---|---|
| `/llms.txt` | short index per [llmstxt.org](https://llmstxt.org) |
| `/llms-full.txt` | flattened plain-text dump (capped at 5 MB) |
| `/graph.jsonld` | schema.org JSON-LD entity / concept / source graph |
| `/sitemap.xml` | standard sitemap with `lastmod` |
| `/rss.xml` | RSS 2.0 of newest sessions |
| `/robots.txt` | AI-friendly robots + link to `llms.txt` |
| `/ai-readme.md` | navigation instructions aimed at AI agents |
| `/manifest.json` | SHA-256 hashes for every file + perf-budget check |

---

## Keyboard shortcuts

Press `?` on any page to see the shortcuts modal. Current set:

| Key | Does |
|---|---|
| `⌘K` / `Ctrl+K` | open command palette |
| `/` | focus search filter (on index pages) |
| `g h` | go to home |
| `g p` | go to projects |
| `g s` | go to sessions |
| `j` / `k` | next / previous row (on table views) |
| `?` | show this shortcut modal |
| `Esc` | close modal / palette |

---

## Theming

Site-wide CSS lives in `llmwiki/render/css.py`. All tokens inherit from the brand system — see [`../maintainers/brand-system.md`](../maintainers/brand-system.md).

Theme toggle (top-right): `light` / `dark`, persists via `localStorage.theme`. System preference (`prefers-color-scheme`) is honoured when no override is set.

---

## Accessibility

WCAG 2.1 AA targeted across the whole site. Specifics in [`../accessibility.md`](../accessibility.md). Notable:

- Every image has an `alt` attribute
- Skip-to-content link appears on every page on keyboard focus
- Focus ring uses the accent colour with 2 px outline + 2 px offset
- `prefers-reduced-motion` honoured (all transitions collapse to 0.01 ms)
- Muted text hits ≥ 4.8:1 contrast in light and ≥ 6.9:1 in dark

---

## Related

- **[CLI reference](cli.md)** — every `python3 -m llmwiki …` subcommand.
- **[Slash commands reference](slash-commands.md)** — the `/wiki-*` surface.
- **[Reader API contract](reader-api.md)** — stable shape of every file the build writes.
- **[Reader-first article shell](reader-shell.md)** — opt-in Wikipedia-style layout for individual pages.
