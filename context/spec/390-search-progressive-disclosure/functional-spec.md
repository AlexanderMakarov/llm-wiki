# Functional Specification: Search shows a short first page, then opens more on request

- **Roadmap Item:** GitHub issue [#390](https://github.com/AlexanderMakarov/llm-wiki/issues/390) — progressive disclosure for assistant and site search results
- **Status:** Completed
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

A search should help its reader choose what to open. Today it hands over nearly everything at once.

In a real wiki of about 3,450 pages, an assistant searching for one common word receives 30,000–40,000 characters. Most of it is never used, and it takes up room the assistant needs for the actual task. Opening a long past session is worse: the largest is over 1.8 million characters and arrives in one piece.

People have the opposite problem on the site. Quick search says "+12 more matching lines" but gives no way to see them without leaving the search.

**Desired outcome:** search, check, then open. The first answer is short and says what was left out. The reader asks for more only where it looks useful.

**Success measures:**

- A first search answer never exceeds 6,000 characters, about a sixth of today's typical size for a common word.
- Almost every wiki page still opens whole in one step. About 99% are under 5,300 characters.
- The Analytics page shows how often a search leads to opening one of its results.

---

## 2. Functional Requirements (The "What")

### 2.1 An assistant's search returns a short first page

- **As an** assistant user, **I want** searches to return a short list of results, **so that** my assistant keeps its attention on my task.
- Each result shows the page's location, title, kind, and up to 2 matching lines of about 200 characters each. When a page has more matching lines, the result says how many.
- One answer holds at most 10 results and at most 6,000 characters. If 10 results would not fit, fewer are listed.
- Matching rules and result order stay as they are now.
- **Acceptance Criteria:**
  - [x] Given a word found on more than 10 pages, when the assistant searches for it, then it receives at most 10 results in at most 6,000 characters.
  - [x] Given a page with 5 matching lines, when it appears in the results, then 2 lines are shown along with a note that 3 more match.
  - [x] Given a word found on 3 pages, when the assistant searches for it, then all 3 are listed and nothing suggests that results are missing.
  - [x] Given any result, when it is listed, then its kind (for example source, concept, or project) is shown.
  - [x] The same limits apply whether the assistant asks for readable text or structured output.

### 2.2 The assistant can ask for the next results

- When results are left out, the answer says how many pages matched and how to get the next ones. If search stopped counting at its existing upper limit, it says "at least" that many.
- The answer also tells the assistant how to open a result.
- **Acceptance Criteria:**
  - [x] Given 25 matching pages, when the assistant follows the instruction for more until the end, then it sees all 25 exactly once, in the same order as today.
  - [x] Given the last results are shown, then the answer does not offer more.
  - [x] Given the assistant asks for results past the end, then it is told there are no more results, not that nothing matched.

### 2.3 Long pages open in parts

- Opening a page returns at most 20,000 characters. A shorter page opens whole, exactly as today.
- A longer page stops at a line break where possible. The answer then says which lines are shown, how many the page has, and how to continue.
- The assistant can start at a chosen line, such as a line number shown in a search result.
- **Acceptance Criteria:**
  - [x] Given a page under the limit, when it is opened, then its full text appears with nothing added.
  - [x] Given a page over the limit, when the assistant follows the instruction to continue until the end, then it has received the whole page with no gaps or repeats.
  - [x] Given a search result showing line 840 of a long session, when the assistant opens the session at line 840, then the text begins there.
  - [x] Given a start line past the end of the page, when it is opened, then the answer says how many lines the page has.

### 2.4 Site quick search expands in place

- Each row in the Wiki and Site groups starts collapsed and takes at most 4 lines: title, details, and up to 2 highlighted lines.
- The separate "+N more matching lines" line goes away. A "+N lines" control at the right end of the details line replaces it. Using it shows the other matching lines in the same row, and using it again hides them.
- **Acceptance Criteria:**
  - [x] Given a row with more than 2 matching lines, when I click "+N lines", then the rest appear in that row with the searched word highlighted, and search stays open.
  - [x] Given any collapsed row, then it takes at most 4 lines.
  - [x] Given an expanded row, when I click the control again, then the row returns to 2 lines.
  - [x] Given a row whose page cannot be opened on the site, when I use its control, then it still expands.
  - [x] Given I use only the keyboard, when I move to the control with Tab and press Enter or Space, then the row expands or collapses and no page opens.
  - [x] Given a row with 2 or fewer matching lines, then it has no control.
  - [x] Given I change the search text, then all rows start collapsed again.
  - [x] Clicking elsewhere on a row, and pressing Enter in the search box, still open the page as before.

### 2.5 Analytics shows whether searches lead somewhere

- The Analytics page shows how many assistant searches were followed by opening one of the pages they listed, out of all searches that found something.
- A search counts once, however many of its results are opened. Opening a page that no recent search listed does not count.
- Searches made before this change are left out of the figure.
- **Acceptance Criteria:**
  - [x] Given 4 searches with results, of which 1 led to opening a listed page, when the site is rebuilt, then Analytics shows 1 of 4 (25%).
  - [x] Given an assistant opens 3 pages from one search, then that search counts once.
  - [x] Given no searches since this change, then Analytics shows that there is no data yet rather than 0%.

### 2.6 The two steps are documented

- **Acceptance Criteria:**
  - [x] The assistant-tool and site reference pages describe the search-then-open steps and the limits.
  - [x] The assistant's own tool descriptions state the limits and how to get more.
  - [x] The upgrade guide says that search answers and long pages now arrive in parts.

---

## 3. Scope and Boundaries

### In-Scope

- Word search by assistants, in both output styles.
- Opening wiki pages and past sessions in parts.
- Expanding quick-search rows on the site.
- One Analytics figure for searches that led to an opened page.
- Documentation for the above.

### Out-of-Scope

- Changing what matches or how results are ordered, including ranked search (#392).
- Further visual polish of quick search (#393, delivered).
- The assistant's question-answering search, which is already short, and its lists of sessions or of pages by tag, confidence, or state.
- Candidate review and curation.
- Adding search results to conversations automatically.
- All other roadmap items.
