# Technical Specification: Native-script path & URL segments (#383)

- **Functional Specification:** [`functional-spec.md`](./functional-spec.md)
- **Status:** Approved
- **Author(s):** 4ellendger

---

## 1. High-Level Technical Approach

Replace ASCII-only / per-script transliteration for **path and URL segments** with one shared **native-script segment** API (stdlib only): keep Unicode letters after light cleanup; reject traversal; shorten long names with a dual byte-cap and head+tail cut; when materializing on disk, **try preferred name → on `OSError` use stable `doc-{sha256[:12]}`**. Site hrefs percent-encode the same logical segments so FS name and URL agree. Delete reliance on `_CYRILLIC` (and any new Armenian table) as the naming strategy. One shared containment helper; every path/URL segment minting site calls the shared APIs (DRY).

---

## 2. Proposed Solution & Implementation Plan

### Shared module

Add `llmwiki/path_names.py` (thin re-exports / wrappers from `slugs.slugify` for existing callers):

| API | Responsibility |
| --- | --- |
| `path_segment(text) -> str` | NFC; strip controls/NUL; fold whitespace & punctuation to `-`; **allow** Unicode letters/marks/numbers + `.` `_` `-`; **reject** empty, `.`, `..`, `/`, `\`; apply **length policy** below; return `""` if nothing usable |
| `opaque_segment(text) -> str` | Stable `doc-` + first 12 hex of SHA-256 over NFC `text` |
| `href_segment(segment) -> str` | `urllib.parse.quote(segment, safe="._-")` |
| `ensure_under_root(path, root) -> Path` | Resolve both; require `path` under `root` via `relative_to` (or equivalent); raise/return reject on escape. **Single** containment implementation |
| `materialize_dir` / `materialize_file` | Prefer `path_segment` name under parent; `ensure_under_root`; on `OSError` retry with `opaque_segment`; return `(path, used_fallback)`; notify caller so CLI can report fallback |

`add_doc` and MCP `_safe_path` **call** `ensure_under_root` for containment (MCP may still apply extra deny rules for `.git` / dotfiles on top — not a second containment algorithm).

### Length / shorten policy

Hard FS rule: final path component (`stem` + optional `-{n}` + `.md`) ≤ **255** UTF-8 bytes (`NAME_MAX`).

Readability / uniqueness caps on the **stem** before collision suffix:

| Content | Max stem bytes |
| --- | --- |
| Latin-only (every letter/digit encodes as 1-byte UTF-8 after cleanup) | **80** |
| Any multi-byte letter present (Armenian, Cyrillic, CJK, …) | **246** |

When over the cap, **shorten** (do not prefix-only truncate):

1. Separator: ASCII `--` (2 bytes).
2. Remaining budget split roughly in half: **head** bytes from the start + `--` + **tail** bytes from the end.
3. Cuts only on UTF-8 code-point boundaries.
4. Then `_dedupe` may append `-2`, `-3`, …; enforce final component ≤ 255.

### `slugify` / docs add

- `slugify` → wrapper around `path_segment` (casefold then clean).
- Remove `_CYRILLIC` as required for non-empty slugs.
- `resolve_write_target` / `write_raw_doc` use `materialize_*`.
- Empty `--project` after segment still `AddError` (no raw-string fallback).

### Safe-segment gates (one policy)

Route through `path_segment` / shared `is_safe_segment`:

- `raw_docs_site._SAFE_SEG_RE`
- `build._safe_slug`
- `migrate_whole_document_storage._SAFE_SEGMENT_RE`
- `adapters/base._safe_project_slug` (adapters that bypass it should call the shared helper)

### URL builders

- Document/session/project hrefs: join `href_segment`-encoded parts; FS keeps Unicode; keep `html.escape` on attributes.
- Align topic-chip quoting with `href_segment`.

### Other call sites

Migrate path/URL segment minting: `topics.topic_slug`, `categories` tag filenames, `synth.pipeline._normalise_slug` (converge API).

**Leave ASCII-tight (documented):** `_validate_overview_slug` (prompt gate); `automation_units` systemd ids; optional HTML in-page anchors if not trivially shared. **Out of functional scope:** encoded-dir session project loss (#383 comment). **No** Windows device-name handling.

### Docs / changelog

- CHANGELOG + reference note: native letters kept; head+tail shorten; hash fallback on FS refusal; Linux Unicode volumes; no Windows filename support claimed.
- UPGRADING: behavior flip for new writes; no bulk rename of old digit-only folders.

---

## 3. Impact and Risk Analysis

| Risk | Mitigation |
| --- | --- |
| Gate drift (add writes Unicode, site skips) | One predicate; add→build test |
| Href/FS mismatch | Same logical segment; encode only in `href_segment` |
| Head+tail still collide | `_dedupe` `-2`…; title remains search key |
| Mid-codepoint cut | Boundary-safe UTF-8 slicing |
| Prompt injection via Unicode in overview | Keep `_validate_overview_slug` ASCII-tight |
| Missed call site | Grep inventory + PR checklist |

---

## 4. Testing Strategy

- Unit: `path_segment` retain Armenian/CJK/Cyrillic; Latin accents; reject `..` `/` empty; Latin >80 → head+`--`+tail at 80 bytes; multi-byte long → 246; `opaque_segment` stable; `ensure_under_root` rejects escape.
- `materialize_*`: forced `OSError` → hash + `used_fallback`; notice path for CLI.
- Integration (TMP_VAULT): add non-Latin title → native-script path → build includes page → search by title.
- Update `test_slugs`, `test_add_doc`, `test_path_traversal`, raw-docs scan tests that assumed ASCII-only skip.
- No new runtime deps; ruff + full pytest.
