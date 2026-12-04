# Tasks: Native-script path & URL segments (#383)

## Slices

- [x] **Slice 1: Shared `path_names` API (segment, shorten, opaque, containment)**

  - [x] Add `llmwiki/path_names.py` with `path_segment`, `opaque_segment`, `href_segment`, `ensure_under_root`, Latin-80 / multi-byte-246 caps, head+`--`+tail shorten on UTF-8 boundaries; unit tests covering retain Armenian/CJK/Cyrillic, reject traversal, shorten behavior, stable opaque ids, containment escape. **[Agent: python-pro]**
  - [x] Verify: `pytest` on the new unit module only — all green; delete any temp artifacts. **[Agent: python-pro]**


- [x] **Slice 2: `slugify` + docs add use shared API + materialize fallback**

  - [x] Rewire `slugs.slugify` to `path_segment`; remove `_CYRILLIC` as naming strategy; add `materialize_dir` / `materialize_file`; wire `add_doc.resolve_write_target` / `write_raw_doc` through them with operator-visible fallback notice; update `test_slugs` / `test_add_doc`. **[Agent: python-pro]**
  - [x] Verify: add a non-Latin title into `$TMP_VAULT` via `python3 -m llmwiki` / library write — path keeps native letters; mock/`OSError` path yields `doc-…` and notice; pytest green for touched tests. **[Agent: python-pro]**

- [x] **Slice 3: Safe-segment gates + URL href encoding agree with FS**

  - [x] Route `raw_docs_site`, `build._safe_slug`, migrate whole-doc segment check, `adapters/base._safe_project_slug` through shared safe-segment helpers; encode document/site hrefs with `href_segment`; MCP `_safe_path` containment via `ensure_under_root`. **[Agent: python-pro]**
  - [x] Verify: add non-Latin doc → `build` includes it (not skipped); href percent-encodes; traversal tests still pass; clean artifacts. **[Agent: python-pro]**

- [x] **Slice 4: Remaining path/URL mint call sites + docs**

  - [x] Converge `topics.topic_slug`, categories tag filenames, `synth.pipeline._normalise_slug` (and any remaining grepped mint sites in scope); leave overview-prompt / automation unit ids ASCII-tight with comments; CHANGELOG + reference/UPGRADING notes. **[Agent: python-pro]**
  - [x] Verify: ruff + targeted pytest; grep shows no stray ASCII-only path mint for in-scope surfaces. **[Agent: python-pro]**

- [x] **Slice 5: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [x] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 383-native-script-paths` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [x] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
