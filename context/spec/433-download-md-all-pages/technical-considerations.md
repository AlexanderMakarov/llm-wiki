# Technical Specification: Download .md on every document and wiki page

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

The button is a plain link whose `href` is the relative path from the HTML page to the original in the vault, such as `../../wiki/entities/Foo.md`. The build writes no new files. One small module computes the path and renders the button; the document, topic, and project renderers call it.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### New module `llmwiki/render/page_actions.py`

| Function | Responsibility |
|---|---|
| `vault_file_href(src, page_path, *, vault_root, site_dir)` | Relative, percent-encoded path from the page to `src`. `None` when the site folder is not inside the vault, or when `src` is missing or resolves outside the vault. |
| `vault_file_actions(hrefs)` | `<div class="session-actions" data-vault-file>` with one `<a class="btn" … download>` per path: `Download .md`, or `Download part N .md` when there are several. Empty string when no path is given. |

### Renderers

- `llmwiki/raw_docs_site.py`, `render_document_pages`: links to each `part.path`, placed between the breadcrumbs and the document layout, as on session pages. The part copies already under `site/documents/` serve the "(raw)" provenance links and do not change.
- `llmwiki/topics_page.py`, `build_topic_pages`: links to the node's `wiki_path`, placed above the page content.
- `llmwiki/build.py`, `render_project_page`: links to `wiki/projects/<slug>.md` unless `project_topics.is_project_stub` says the page holds only the seeded note; the topic page applies the same rule. Placed near the top, after the disk path and before the heatmap.
- `llmwiki/render/js.py`: when the page is not opened over `file:`, hide every `[data-vault-file]` row.

### Styling

Reuse `.session-actions` and `.btn`. The print stylesheet already hides `.session-actions`. New CSS only if the browser check shows a defect.

### Documentation

- `docs/reference/ui.md`: raw documents, project detail, and topic pages.
- `CHANGELOG.md`: one *Added* entry with a release note.

---

## 3. Impact and Risk Analysis

- **Machine paths:** the path is relative and exists only when the site folder is inside the vault. CI and GitHub Pages build outside it, so their pages carry no link.
- **Symlinks:** a page file that resolves outside the vault gets no button.
- **Stale link:** a vault file renamed after the build leaves the link dead until the next build.
- **Without JavaScript over HTTP:** the button stays visible and returns 404.
- **Related pages panel:** `script.js` finds session pages by `.session-actions a.btn`, but it also requires the session metadata comment, which these pages lack. It stays off.

---

## 4. Testing Strategy

- Extend the existing document, topic, and project page tests: the link resolves to the original file; no button without a wiki page, for a site outside the vault, or for a symlink out of the vault; one link per part; non-Latin names; no new `.md` files under `site/`.
- One full build: every vault link on the site resolves to a file.
- Browser check on a throwaway vault: look beside a session page in light, dark, and phone width; print view; the link opens the original from disk; the row is hidden over a local web server.
