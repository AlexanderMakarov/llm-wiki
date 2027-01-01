# Tasks: Search shows a short first page, then opens more on request

Spec: [functional-spec.md](functional-spec.md) · Design: [technical-considerations.md](technical-considerations.md)

- [ ] **Slice 1: An assistant's term search returns a short first page and continues on request**
  - [ ] Add `llmwiki/search/disclosure.py` (limits, search-budget fitting) and `MatchedPage.kind`; use them in `wiki_search` term mode with `offset`, in text and JSON. Update the tool description and CLI docstrings. Extend `tests/mcp/test_tools.py`, `tests/mcp/test_safety.py`, `tests/test_agent_eval.py`; add `tests/test_search_disclosure.py`. **[Agent: python-development:python-pro]**
  - [ ] Verify: against the throwaway vault, walk a 25-page result to the end in both formats and confirm each page appears once in engine order and no answer exceeds 6,000 characters. Delete temporary files. **[Agent: python-development:python-pro]**
- [ ] **Slice 2: Long pages open in parts**
  - [ ] Add page cutting to `disclosure.py`; add `start_line` and `start_char` to `wiki_read_page` with the range footer. Cover short pages unchanged, joined parts equal to the original, a line longer than the limit, and a start past the end. **[Agent: python-development:python-pro]**
  - [ ] Verify: open a long raw session at a line number taken from a search result, then follow the footer to the end. Delete temporary files. **[Agent: python-development:python-pro]**
- [ ] **Slice 3: Site quick search has compact rows that expand in place**
  - [ ] In `render/js.py` and `render/css.py`, move the control to the details line, render extra lines hidden, add the toggle handler, drop `aria-disabled`, and guard page shortcuts while focus is in the palette. Extend `tests/render/test_palette_match.py` and `tests/e2e/test_search_palette.py`. **[Agent: general-purpose]**
  - [ ] Verify: build the throwaway vault, open the site from disk in a browser, and check click, Enter, Space, inert rows, typing, and the 4-line limit at desktop and phone widths. Delete screenshots. **[Agent: general-purpose]**
- [ ] **Slice 4: Analytics shows searches that led to an opened page**
  - [ ] Track listed paths in the MCP server, write `search_listed` and `opened_from_search`, add `search_followup` to `usage.py` aggregation and compaction, and add the "Searches opened" card. Extend `tests/mcp/test_usage.py` and `tests/test_build_analytics.py`. **[Agent: python-development:python-pro]**
  - [ ] Verify: make 4 searches and open pages from one of them through the server, build, and confirm the card reads 25% and 1 of 4. Delete temporary files. **[Agent: python-development:python-pro]**
- [ ] **Slice 5: The two steps are documented**
  - [ ] Update `docs/reference/mcp.md`, `docs/reference/ui.md`, `docs/reference/state-persistence.md`, `docs/UPGRADING.md`, `CHANGELOG.md`, and the `llmwiki-query` skill. **[Agent: general-purpose]**
  - [ ] Verify: check every stated limit and argument against the code, and run the docs tests. **[Agent: general-purpose]**
- [ ] **Slice 6: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [ ] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 390-search-progressive-disclosure` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [ ] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
