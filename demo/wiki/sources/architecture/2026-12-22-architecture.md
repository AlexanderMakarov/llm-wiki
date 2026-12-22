---
title: "Architecture"
type: source
tags: [wiki-add, raw-doc, architecture, karpathy-llm-wiki, build-layers, vault-state, static-site-generation]
date: 2026-12-22
source_file: raw/docs/architecture/architecture.md
project: architecture
model: 
last_updated: 2026-12-22
---
## Summary

This document is the architecture reference for llmwiki. It describes two overlapping structures: the conceptual three-layer Karpathy wiki (`raw/` → `wiki/` → `site/`) and an eight-layer implementation breakdown across Python modules, templates, scripts, adapters, and CI. It is a repository doc ingested into the wiki as a raw document; it states no draft or unofficial status.

## Key Claims

- The conceptual model is three layers: immutable `raw/`, LLM-maintained `wiki/`, and generated `site/`.
- The `raw/` converter writes one markdown file per session under `raw/sessions/<project>/`, and the document says that if a source is wrong, the converter should be fixed rather than the output.
- Trusted entity and concept hubs require human-or-agent review of candidates; the document says synthesis alone does not auto-promote them.
- `llmwiki/convert.py` is the L0 owner and is idempotent, tracks mtime in `<vault>/llmwiki-state.json`, skips files with a record younger than 60 minutes, and redacts API keys, tokens, and emails by default; home-path usernames are redacted only when `redaction.redact_username: true`.
- The wiki layer is written by the coding agent through `/wiki-ingest`, `/wiki-query`, and `/wiki-lint`, not by llmwiki directly.
- `llmwiki/build.py` is the site generator. Its only runtime dependency is `python-markdown`; syntax highlighting loads from a pinned jsdelivr CDN.
- Documents enter `raw/docs/` either through the producer queue or synchronously via `llmwiki add`; synthesis chunks long bodies in memory, and legacy `-NN` series on disk are merged offline with `llmwiki migrate whole-document-storage`.
- Design principles state: stdlib first, privacy by default, idempotent operations, localhost only with no telemetry, one file per concern, and an agent-agnostic core.

## Key Quotes

> "Contradictions are recorded as one bullet per conflicting page, quoting each side, not silently overwritten" — the wiki's contradiction-handling rule, which the document states applies to pages in `wiki/`.

> "If a source is wrong, fix the converter, not the output." — the stated rule for the immutable `raw/` layer.

## Connections

- [[llmwiki]] (entity) — the project this architecture document describes
  - fact: The document describes llmwiki's two structures: the Karpathy three-layer wiki and an eight-layer build.
- [[Wiki Synthesis]] (concept) — the synthesis step that populates `wiki/sources/` and harvests candidates
  - fact: `llmwiki synth` also harvests candidates into `wiki/candidates/` by default.
- [[Adapters]] (concept) — the L6 layer where one file per agent discovers session stores
  - fact: Each adapter subclasses `BaseAdapter` and does three things: locate the session store, discover `.jsonl` files, and derive a project slug.
- [[Static Site]] (concept) — the L2 build that renders `site/` HTML
  - fact: `llmwiki/build.py` converts files under `raw/sessions/` and hand-authored `wiki/` files into static HTML.
- [[Obsidian]] (entity) — not referenced in this document; omitted.
- [[Claude Code]] (entity) — the coding agent whose slash commands write the wiki layer
  - fact: The wiki layer is written by the coding agent via `/wiki-ingest`, `/wiki-query`, and `/wiki-lint`, and `CLAUDE.md` is the Claude Code schema.
- [[GitHub Actions]] (entity) — the CI layer
  - fact: `ci.yml` runs lint, tests, and a build smoke on every push and PR, and `pages.yml` deploys to GitHub Pages on tag push.
- [[GitHub Pages]] (entity) — the deployment target for the site
  - fact: `pages.yml` builds and deploys to GitHub Pages on tag push.
- [[Lint Rules]] (concept) — the `/wiki-lint` workflow is named in the document
  - fact: The Lint workflow is exposed as the `/wiki-lint` slash command.
- [[Frontmatter]] (concept) — YAML metadata on session markdown files
  - fact: Each converted session file has YAML frontmatter with fields such as project, started, model, tools_used, and gitBranch.

## Contradictions

Not checked against existing wiki content.