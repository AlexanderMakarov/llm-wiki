---
title: "Reader-first article shell"
type: source
tags: [wiki-add, raw-doc, reference-reader-shell, article-layout, opt-in-rendering, xss-safety, accessibility]
date: 2026-12-22
source_file: raw/docs/reference-reader-shell/reader-first-article-shell.md
project: reference-reader-shell
model: 
last_updated: 2026-12-22
---
## Summary

The document is a reference page for the "reader-first article shell," a Wikipedia-style encyclopedia layout for wiki pages, scaffolded in v1.2.0 (#112). It states the shell is opt-in per page via a `reader_shell: true` frontmatter flag, with default rendering unchanged, and that gradual adoption across the 647 session pages is deferred to follow-up PRs. It also lists live adopters as of v1.1.0-rc8, which is a version-number inconsistency within the text itself.

## Key Claims

- Pages render through the reader shell only when `reader_shell: true` is set in frontmatter; pages without the flag render through the existing pipeline "exactly as before."
- Every slot in the shell is optional, and empty slots collapse rather than rendering empty chrome.
- Infobox fields are auto-extracted from a fixed list (`INFOBOX_FIELDS_IN_ORDER`); unknown frontmatter keys are not surfaced unless added to that list and the label map.
- Shell CSS is scoped under `.reader-shell` so existing selectors are not redefined; it is inlined into the main stylesheet at build time.
- Layout changes across three breakpoints: single column at ≤760px, two columns at 761–1100px (drawer hidden), three columns at ≥1101px.
- All slots except `body_html` are HTML-escaped at render time; `body_html` is trusted and passed through verbatim because it comes from the build pipeline's markdown renderer.
- Explicitly out of scope for #112: the revision-tracking pipeline (callers pass an empty list or derive from git log), automatic `see_also` extraction (callers parse `## Connections` themselves), and bulk conversion of existing session pages.
- The document states that `demo/wiki/entities/Claude Code.md` is a live adopter, while project pages such as `demo/wiki/projects/llm-wiki.md` are seeded at build time and must have the flag set manually after `llmwiki build --seed-project-stubs`.

## Key Quotes

> "Pages without the flag render through the existing pipeline **exactly as before**." — states the default-off guarantee for existing pages.

> "`body_html` is trusted (comes from the build pipeline's markdown renderer) — passed through verbatim." — the only slot exempt from escaping.

> "Every slot is **optional** — empty ones collapse (no empty chrome)." — the slot contract.

## Connections

- [[llmwiki]] (entity) — the project whose wiki pages and build pipeline this shell renders within
  - fact: The shell is implemented in `llmwiki/reader_shell.py` and its CSS lives in `llmwiki/render/css.py`.
  - fact: Pages adopt the shell by adding `reader_shell: true` and rebuilding with `llmwiki build`.
- [[Static Site]] (concept) — the shell is a page-rendering layout within the generated static site
  - fact: Shell CSS is inlined into the main site stylesheet at build time.
- [[Wikilinks]] (concept) — the `## Connections` section's outbound wikilinks feed the see-also slot when callers parse them with `WIKILINK_RE`
  - fact: Callers parse `## Connections` using `WIKILINK_RE` from `llmwiki/wikilinks.py`.
- [[Frontmatter]] (concept) — the shell is driven by frontmatter fields such as `reader_shell`, `title`, `subtitle`, and `drawer_links`
  - fact: Infobox values come from frontmatter fields listed in `INFOBOX_FIELDS_IN_ORDER`.
- [[Claude Code]] (entity) — named as a live adopter page using the shell
  - fact: `demo/wiki/entities/Claude Code.md` is listed as having `reader_shell: true` as of v1.1.0-rc8.
- [[Obsidian]] (entity) — no direct mention in the text; omitted.

## Contradictions

Not checked against existing wiki content.