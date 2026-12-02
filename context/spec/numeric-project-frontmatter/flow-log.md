# Flow log — number-shaped session `project:` crashes synth

## fix — diagnose (2026-12-02)
- Symptom (scheduled `llmwiki all`): one source failed with `unsupported operand type(s) for /: 'PosixPath' and 'int'`, then `synth` stopped on `'<' not supported between instances of 'int' and 'str'` at `synthesize_new_sessions` sorting `projects_touched` for the log entry.
- Cause: a session whose cwd ends in a non-ASCII folder gets a digits-only project such as `-2025` (Claude Code encodes non-ASCII cwd characters as `-`; `project_slug_from_encoded_dir` keeps the tail). The converter writes it unquoted; `_frontmatter.parse_frontmatter` coerced it to int.
- Prior art: #265 put `slug` in `TEXT_KEYS` for the same reason.
- Classification: **conformance** — `project:` names the folder under `wiki/sources/` and must read back as written; no functional-spec to amend.

## fix — fix + regression tests (2026-12-02)
- `llmwiki/_frontmatter.py`: `TEXT_KEYS` gains `project`.
- `tests/synth/test_numeric_project.py`: `-2025`, `2025`, `0123`, `12e4`, `true` parse as text; one synth run with a numeric and a text project files both pages and completes. RED on `main` with both errors from the symptom; green with the fix.
- `CHANGELOG.md`: *Fixed* entry under `[Unreleased]`.
- Static gate: `ruff check` clean; full `pytest tests/` exit 0.
- Link keyword: none — no issue owns this crash. The lossy slug itself is noted on #383 (separate fix: derive the project from frontmatter `cwd:`).
