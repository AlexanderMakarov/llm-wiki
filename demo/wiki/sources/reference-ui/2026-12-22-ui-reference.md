---
title: "UI reference"
type: source
tags: [wiki-add, raw-doc, reference-ui, llmwiki-ui, static-site-navigation, candidates-review, topic-pages, graph-viewer]
date: 2026-12-22
source_file: raw/docs/reference-ui/ui-reference.md
project: reference-ui
model: 
last_updated: 2026-12-22
---
## Summary

This document is a UI reference for the llmwiki compiled static site (`llmwiki build` → `site/`). It describes every screen on the site, including the top navigation, Home, Raw, Candidates, Graph, Topics, Projects, Sessions, Analytics, Models, Docs, Prototypes, the command palette, search indexes, AI-consumable exports, shortcuts, theming, and accessibility. The frontmatter marks it as a `source` page for a `docs/reference/ui.md` file added via `wiki-add`; the body itself is labeled `type: navigation` with `docs_shell: true`, and it does not state a draft or unofficial status.

## Key Claims

- The site is plain static files; it can be opened as `site/index.html` in a browser or published to any static host.
- Every page carries the same header nav, and `⌘K` opens the command palette from any page.
- The Home page is queue-first and shows a problems banner (`role="alert"`) when schedule overdue, setup outdated, a last sync/synth/build/run failure, or lint errors exist; the banner is hidden when clean.
- The Raw surface groups files sharing a base slug (e.g. `runbook.md`, `runbook-01.md`) into one logical document, and opening one lands on a unified reader with `#part-NN` anchors.
- The Raw quick filter lists titles starting with the query before titles that only contain it, and keeps ancestor folders of matches visible.
- Candidates decisions are browser state only; nothing runs until the assembled `llmwiki candidates apply --vault <vault> --actions -` command is run.
- A Discard decision requires a reason; a blank reason holds the row back from the batch. The optional Redirect links to field is only valid on a discard row.
- `llmwiki candidates apply` rebuilds `site/` after a successful batch unless `--no-rebuild` is passed.
- A topic gets no page when it has no connected topics and no content of its own; such a topic is absent from the topic index, `⌘K`, and the graph, though its wiki page remains searchable with no link.
- Topic index lists topics in three sections (Entities, Concepts, Other topics), ordered by session count then link count within each section.
- Project topics backed by a page under `wiki/projects/` link to the project detail page rather than a topic page, unless no project page was built.
- The Wiki group in `⌘K` uses literal, case-insensitive substring matching with no scoring; while any Site-only structured filter (`type:`, `project:`, `model:`, `date:`, `tags:`, `sort:`) is active, the Wiki group shows no rows.
- The graph's offline fallback shows an inline notice (`#offline-notice`) if vis-network or `graph-viewer.js` fails to load; vis-network is pinned to 9.1.9 and vendored at build time.
- The Prototypes hub holds six review-only UI states, each marked as "Prototype — not a live page."

## Key Quotes

> "Every page in the site carries the same header nav. Keyboard: `⌘K` opens the command palette from any page." — establishes the global navigation and palette entry point.

> "A topic is skipped when it has *no connected topics* **and** *no content of its own*" — the document's stated condition for omitting a topic page; both halves are required.

> "Red is deliberately not a kind colour: the map already spends it on two states — the orphan border and a live search match" — explains why the graph palette avoids red.

## Connections

- [[llmwiki]] (entity) — the project whose compiled static site this UI reference describes
  - fact: The site is produced by `llmwiki build` into `site/`.
- [[Static Site]] (concept) — the generated browsable HTML site this document covers
  - fact: The site is plain files and can be published to any static host.
- [[Wikilinks]] (concept) — wikilink targets in page content resolve to topic, project, or session pages, and degrade to plain text otherwise
  - fact: `[[wikilinks]]` in topic page content resolve to the wherever the topic resolved, and anything else degrades to plain text.
- [[Knowledge Graph]] (concept) — the interactive graph view of pages and topics on `/graph.html`
  - fact: Node colours map one per kind; red is reserved for orphan borders and live search matches.
- [[Lint Rules]] (concept) — lint errors feed the Home problems banner
  - fact: Lint errors (the `[error]` gate) are one of the conditions that show the Home problems banner.
- [[Frontmatter]] (concept) — frontmatter `type`, `kind`, and `topics` drive badges, filters, and chips
  - fact: The `⌘K` badge reads `kind` when present and `type` otherwise; topic chips come from frontmatter `topics: []`.
- [[Claude Code]] (entity) — agents such as Claude are listed as agent badges on project cards
  - fact: Project cards show agent badges for Claude, Codex, Copilot, Cursor, and Gemini.
- [[MCP Server]] (entity) — the MCP surface whose telemetry feeds the Analytics MCP usage section
  - fact: The Analytics MCP section reports MCP telemetry only, not `file://` browsing.
- [[GitHub Pages]] (entity) — a static host the site can be published to
  - fact: The document says `site/` can be published to any static host, without naming GitHub Pages specifically.

## Contradictions

Not checked against existing wiki content.