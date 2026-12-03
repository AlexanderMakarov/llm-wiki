# Flow log — 383-native-script-paths

## fetch-ticket / resume / workspace

- Issue #383 open; labels enhancement, self-heal; routed via `/implement-feature` (no bug label).
- BRANCH=`feat/383-armenian-slugify`, WT=`.claude/worktrees/feat-383-armenian-slugify`, MAIN=`/home/i4ellendger/code/llm-wiki`, TMP_VAULT=`$WT/.worktree-vault`.
- Pre-spec tech investigation: reject per-alphabet map farm; lock light approach C (native-script path/URL segments + shared FS try→hash).
- Next: `/awos:spec` approval.

## specs — functional

- User accepted functional draft (native-script paths/URLs, DRY helpers, no Windows, no transliteration libs/LLM, no bulk rename, session encoded-dir out of scope).
- Wrote `context/spec/383-native-script-paths/functional-spec.md` (Status: Approved).
- Next: `/awos:tech` draft → user accept.

## specs — technical

- User accepted tech with amendments: shared `ensure_under_root` (DRY with add_doc/MCP); stem caps Latin 80 bytes / multi-byte 246 bytes; head+`--`+tail shorten; `doc-`+12 hex opaque; no Windows.
- Wrote `technical-considerations.md` (Status: Approved).
- Next: `/awos:tasks` then commit-specs.

## specs — tasks

- Wrote `tasks.md` (5 slices: path_names API → slugify/add materialize → gates/hrefs → remaining call sites+docs → testing-expert regression). Agents: `python-pro`, `testing-expert`.
- Informational only (no draft Approve gate under `/implement-feature`).
- Next: commit specs on BRANCH.
