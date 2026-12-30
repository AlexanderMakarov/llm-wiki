# Technical Specification: Test runs clean up their temporary folders

- **Functional Specification:** [functional-spec.md](./functional-spec.md)
- **Status:** Completed
- **Author(s):** 4ellendger

---

## 1. High-Level Technical Approach

Remove the two per-test sandbox folders when each test ends, and set pytest to keep `tmp_path` only for failed tests. Remove the path-keyed source-file index cache from the product, because folder names now repeat within a run.

---

## 2. Proposed Solution & Implementation Plan (The "How")

| File | Change |
|---|---|
| `tests/conftest.py` | `_isolate_default_vault` and `settings_sandbox` remove their folder after `yield`. Removal is best effort (`ignore_errors=True`), as pytest does for `tmp_path`, so a locked file cannot fail a passing test. |
| `pyproject.toml` | `tmp_path_retention_policy = "failed"` under `[tool.pytest.ini_options]`. |
| `llmwiki/trace.py` | Remove `_SOURCE_FILE_INDEX_CACHE`. A lookup without `index=` scans the vault. |
| `tests/test_source_file_index.py` | Drop the manual cache clearing. Add a check that a lookup without `index=` sees a changed vault. |
| `tests/test_temp_folder_cleanup.py` (new) | Runs a small child pytest with the real fixtures and settings, and checks what is left on disk. |
| `docs/CODING_STANDARDS.md` | One sentence under **Isolation**: folders of passing tests are removed, and paths can repeat within a run. |

**Why the cache goes.** pytest numbers folders from the highest one that exists. Once a passing test's folder is gone, the next test with the same first 30 characters in its name gets the same path. The cache maps a vault path to its index and never checks the vault again, so the second test reads the first one's data. In a trial full run this broke one test in `tests/test_provenance_sources_links.py`.

**Why remove it instead of detecting changes.** `build.py` and `raw_docs_site.py` build one index per run and pass it as `index=`, so no production path uses the cache. Detecting edits would need a check of every source page on each lookup.

**One-time cleanup.** After the final full run, delete this project's old runs under the system temp folder's `pytest-of-<user>`. Delete only runs that contain `llmwiki-default-vault*`, and only when no pytest is running.

---

## 3. Impact and Risk Analysis

- **Build speed:** unchanged, because builds pass `index=`.
- **Other path-keyed state:** the trial run showed no other failures. The final full run must be green.
- **`--basetemp` runs:** pytest does not delete a folder the user names. Only the per-test folders, and `tmp_path` of passing tests, are removed there.
- **After a failing run:** folders shared by a group of tests stay. This is out of scope in the functional spec.
- **CI:** no workflow changes.

---

## 4. Testing Strategy

- Child run, all passing: no run folder content remains.
- Child run, one failing: the failing test's `tmp_path` file remains. No `settings*` or `llmwiki-default-vault*` folder does, and neither does the passing test's `tmp_path`.
- A lookup without `index=` returns the current page after the vault changes.
- Full suite with a separate temp root: green, and no run folder content remains.
