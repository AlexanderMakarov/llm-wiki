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

## commit-specs

- Commit `f10c584` docs: add spec for #383 native-script path and URL segments.
- Next: `/awos:implement`.

## implement

- Slice 1–4 via `python-pro`; Slice 5 via `testing-expert` (unblocked with CONTRIBUTING pytest stack).
- All tasks `[x]`. Updated pytest-best-practices skill separately (leave out of product commit unless asked).
- Next: verify / smoke confirm / local review.

## verify / local-review

- Local TMP_VAULT verification OK: native FS paths, distinct same-month Armenian titles, percent-encoded hrefs in documents-tree/raw.html, build emits native document pages; materialize fallback to `doc-…` on forced OSError.
- LIVE vault lint: unrelated index_sync gaps only.
- Review file: `context/spec/383-native-script-paths/review.md` — Verdict Request changes; Blockers 1; Nits 2.
- Keep/drop: keep all. Fixed FileExistsError→opaque fallback (only EINVAL/ENAMETOOLONG retry). User asked to commit pytest-skill updates (overrides leave-unstaged nit).
- Next: commit-push (skill chore + feat #383).

## commit-push

- Issue link keyword for PR: `Closes #383` — acceptance criteria for native-script paths/URLs + shared materialize are delivered; encoded-dir session project loss remains out of scope per issue comment / functional Out-of-Scope.
- Skill update committed separately (`e17f480`). Feature commit next; then push + PR.

## Follow-up #440

Claude Code session import and MCP attribution recover native-script project names from the working directory. The existing encoded-directory rule remains the fallback for import. The offline `claude-project-slugs` migration re-files existing sessions and source pages and retains ambiguous project profiles as links to the recovered projects.

The local review follow-up preserves username redaction and existing exclusions, bounds transcript and session HTML filenames, and repairs scalar provenance and relative Markdown links. Shared source basenames use qualified references.
