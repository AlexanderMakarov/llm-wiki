# Technical Specification: Search shows a short first page, then opens more on request

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

Change what is rendered, not what is matched. `search_match` and its 200-page / 200-line caps stay as they are, so the site's Wiki group keeps returning the same pages in the same order as the assistant (#248).

Four parts:

1. A new pure module, `llmwiki/search/disclosure.py`, cuts a match result into a page of hits and a long text into parts.
2. The MCP server uses it in `wiki_search` term mode and `wiki_read_page`.
3. The palette renders all matching lines and hides those past the second behind a button.
4. The MCP server links a page read to the search that listed it. `usage.py` adds up the result and Analytics shows it.

No new dependency, config key, CLI command, or vault migration.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### 2.1 `llmwiki/search/disclosure.py` (new)

Pure functions, no I/O. Limits are named constants here, and the tool descriptions read them from here.

| Constant | Value | Meaning |
|---|---|---|
| `HITS_PER_PAGE` | 10 | Most results in one answer |
| `LINES_PER_HIT` | 2 | Matching lines shown per result |
| `LINE_CHARS` | 200 | Window around the match, cut with `extract_snippet` |
| `SEARCH_CHARS` | 6,000 | Whole search answer, footer included |
| `READ_CHARS` | 20,000 | Whole read answer, footer included |

- **Fitting the search budget:** render with up to 10 results. While the answer is too long, drop the last one and render again. One result always remains. Titles and the echoed term are cut to 200 characters, so one result always fits.
- **Cutting a page:** split with `str.splitlines(keepends=True)`, the same line rule `match_page` uses, so line numbers from a search point at the same lines in a read. Stop at the last whole line that fits. A single line longer than the limit is cut inside the line.

`MatchedPage` gains `kind: str = ""`, filled from frontmatter `type` in `match_page`.

### 2.2 `wiki_search`, term mode

New argument: `offset` (integer, default 0), the number of results to skip. A negative or non-integer value is an error.

**Text output.** The header and the `path — title` result lines keep their start, because `scripts/agent_eval` finds listed pages by those lines. The header count is all retained matches, not the ones shown.

```text
25 page(s) matching 'docker':

wiki/concepts/Docker.md — Docker [concept]
  :12: …
  :40: …
  +3 more matching lines

Showing 1–10 of 25 pages. For more, repeat this search with offset=10.
Open a result with wiki_read_page; pass start_line to begin at a line shown above.
truncated: false
budget_exhausted: false
skipped_oversize_files: 0
```

- The "Showing" line appears when results were left out, `offset` is above 0, or the search stopped early. It says "at least 25" when `truncated` or `budget_exhausted` is true, and a second line says that more pages may match.
- A match too deep in a long line for a read from its start gets a `start_char` beside the line number.
- An `offset` past the end returns the header and "No more results".

**JSON output.** Existing keys keep their meaning. `truncated` still reports the engine caps only.

| Key | Change |
|---|---|
| `pages[].kind`, `pages[].more_lines` | New |
| `total_pages`, `total_is_minimum`, `offset`, `next_offset` | New; `next_offset` is `null` on the last page |
| `pages`, `pages[].lines` | Same shape, now limited |

JSON keeps one key per line but drops the indentation (`indent=0`) and ASCII escaping, so spacing and Cyrillic escapes do not use up the budget. The line breaks stay because `scripts/agent_eval` finds results by a `"path": "` at the start of a line.

`extract`, `filter`, `list_sources`, and the `llmwiki search` CLI keep their output. The CLI docstrings that claim a shape shared with MCP are corrected.

### 2.3 `wiki_read_page`

| New argument | Meaning |
|---|---|
| `start_line` | First line to return, from 1. Default 1 |
| `start_char` | Characters to skip in that line. Default 0. Needed only when one line is longer than the limit |

- A file that fits, read from the start, is returned unchanged with no footer.
- Otherwise the answer ends with a footer such as `[Lines 1–412 of 3980. To continue, call wiki_read_page with start_line=413.]`, or `[Lines 3600–3980 of 3980. End of page.]`.
- A `start_line` past the end is an error that names the line count.
- The path allowlist and traversal checks run first and do not change.

### 2.4 Site palette

In `llmwiki/render/js.py`:

- `linesHtml` renders every retained line. Lines past the second go in a `hidden` wrapper. The block stays DOM-free, so the node tests still run it.
- The "+N more matching lines" line is removed. Its replacement is `<button type="button" class="result-more" aria-expanded="false">` at the right end of the details line, reading `+N lines` when closed and `Show less` when open. Its accessible name says what it does, for example "Show 3 more matching lines". The path or details text shortens with an ellipsis before the button does. A Site row without details still gets the line when it has a button.
- `render()` adds the toggle handler. It stops the click from reaching the row, so no page opens.
- Typing renders the list again, which collapses every row.
- Single-key page shortcuts are ignored while focus is inside the open palette. Today only the search box can hold focus there, so they never fired.
- Inert rows lose `aria-disabled`. It would mark the button inside them as disabled. The visible "no page on this site" label stays.

In `llmwiki/render/css.py`: button reset, focus ring, and a rule that keeps `[hidden]` lines hidden.

The added page weight is bounded by the existing 200-line cap per group.

### 2.5 Telemetry and Analytics

**In the server.** Searches report the paths they listed through a private result key, removed before sending like `_hits`. The server keeps the last 50 searches in memory. Extract searches count too, because they also list pages to open.

- A later `offset` page of the same search adds its paths to that search and is not a new search.
- A successful read is matched to the newest search that listed its path. Only the first match per search counts.
- No page list is written to disk.

**On disk.** Three optional fields in `usage/mcp-*.jsonl`, written only when set:

| Field | On | Meaning |
|---|---|---|
| `search_listed` | search | This search found something and is being followed |
| `opened_from_search` | read | First open of a page that a followed search listed |
| `offset` | search, read | How far into the results or the page the call started |

A call with an `offset` continues an earlier one when the same server process already handled the same query. Such calls count as calls, but not as retrievals, page reads, or answers. A page first opened at a reported line has no earlier call, so it counts. So does the first page opened from each search.

`aggregate` and `merge_aggregates` gain `search_followup: {searches, opened}`. It therefore survives monthly compaction in `rollup.json`. Older records lack the fields and are left out.

**On Analytics.** A "Searches opened" card joins the value cards in `viz_wiki_value.py`: `25%` with "1 of 4 searches", or `—` with "no searches recorded yet".

A search result past the end reports an unknown hit count, so it does not lower the answer rate.

### 2.6 Docs

`docs/reference/mcp.md`, `docs/reference/ui.md` (including the stale "after the third" line count), `docs/reference/state-persistence.md`, `docs/UPGRADING.md`, `CHANGELOG.md`, and one line on `offset` and `start_line` in the `llmwiki-query` skill. The opening sentences of the tool descriptions stay as #394 tuned them.

---

## 3. Impact and Risk Analysis

- **System Dependencies:** MCP server, search package, palette, usage rollup, Analytics, `scripts/agent_eval`.

| Risk | Mitigation |
|---|---|
| A client treats one part of a long page as the whole | The footer states the range and the next call; upgrade note |
| Scripts that read JSON expect every page | `next_offset` and `total_pages`; upgrade note |
| The wiki changes between two pages of results | Accepted. Order is by path, so a changed wiki can shift a result by one |
| Site and assistant drift apart | Matching code is not touched; existing parity tests stay |
| Each results page scans the wiki again | Same cost as one search today |
| Followed searches are lost when the server restarts | Accepted. The figure can only be slightly low |
| Agents search well but open less after the wording change | The tuned opening sentences stay; only limits are added |

---

## 4. Testing Strategy

Extend existing files where they cover the area.

- **Pure limits** (`tests/test_search_disclosure.py`, new): budgets hold for long titles, long terms, Cyrillic, and control characters; joined parts equal the original, including one line longer than the limit.
- **MCP** (`tests/mcp/test_tools.py`, `test_safety.py`): walking 25 results gives each once in engine order, in text and JSON; past the end; "at least"; invalid offsets; a line number from a search opens that line; short pages unchanged.
- **Agent eval** (`tests/test_agent_eval.py`): `listed_pages` finds every result in real text and JSON answers.
- **Telemetry** (`tests/mcp/test_usage.py`, `tests/test_build_analytics.py`): 1 of 4; three opens count once; an `offset` page is not a new search; totals survive compaction; no private key reaches the client; empty state.
- **Palette** (`tests/render/test_palette_match.py`, `tests/e2e/test_search_palette.py`): all lines present and the extras hidden; click, Enter, and Space expand without navigating; inert rows expand; typing collapses.
- **By hand:** build the throwaway vault and drive the palette in a browser.
