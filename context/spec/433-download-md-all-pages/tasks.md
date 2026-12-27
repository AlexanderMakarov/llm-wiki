# Tasks — #433 Download .md on every document and wiki page

- [x] **Slice 1: Topic and project pages lead to their wiki page**
  - [x] Add `llmwiki/render/page_actions.py` (`vault_file_href`, `vault_file_actions`) and use it in `build_topic_pages` and `render_project_page`. Extend the existing topic and project page tests. **[Agent: python-development:python-pro]**
  - [x] Hide `[data-vault-file]` rows in `script.js` when the page is not opened over `file:`. **[Agent: python-development:python-pro]**
- [x] **Slice 2: Document pages lead to their original files**
  - [x] Use the helper in `render_document_pages`, one link per part. Extend the existing document page tests. **[Agent: python-development:python-pro]**
- [x] **Slice 3: Docs**
  - [x] Update `docs/reference/ui.md` and `CHANGELOG.md`. **[Agent: python-development:python-pro]**
- [x] **Slice 4: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [x] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 433-download-md-all-pages` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [x] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
