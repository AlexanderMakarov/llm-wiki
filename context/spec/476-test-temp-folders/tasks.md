# Tasks: Test runs clean up their temporary folders (#476)

- [x] **Slice 1: Lookups without an index always read the current vault**
  - [x] Remove `_SOURCE_FILE_INDEX_CACHE` from `llmwiki/trace.py` and update the docstrings. Drop the manual clearing in `tests/test_source_file_index.py` and add a changed-vault check there. **[Agent: python-development:python-pro]**
  - [x] Verify: the changed-vault check fails on the old code and passes on the new; `tests/test_source_file_index.py` and `tests/test_provenance_sources_links.py` pass. **[Agent: python-development:python-pro]**

- [x] **Slice 2: Test runs remove their folders**
  - [x] Remove both per-test folders after `yield` in `tests/conftest.py`, set `tmp_path_retention_policy = "failed"` in `pyproject.toml`, and add one sentence to **Isolation** in `docs/CODING_STANDARDS.md`. **[Agent: python-development:python-pro]**
  - [x] Verify: run a few test modules with a separate temp root and confirm no run folder content remains; delete that temp root. **[Agent: python-development:python-pro]**

- [x] **Slice 3: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [x] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests in `tests/test_temp_folder_cleanup.py` that run a child pytest with the real fixtures and settings, for a passing run and for a run with one failing test. Write tests with RED validation. Annotate with `@spec: 476-test-temp-folders` and `@regression`. **[Agent: testing-expert]**
  - [x] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
