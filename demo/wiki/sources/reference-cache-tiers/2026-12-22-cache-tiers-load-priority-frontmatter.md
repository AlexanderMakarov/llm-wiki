---
title: "Cache tiers — load-priority frontmatter"
type: source
tags: [wiki-add, raw-doc, reference-cache-tiers, wiki-query, context-loading, lint-rules, frontmatter]
date: 2026-12-22
source_file: raw/docs/reference-cache-tiers/cache-tiers-load-priority-frontmatter.md
project: reference-cache-tiers
model: 
last_updated: 2026-12-22
---
## Summary

This document describes the cache tiers feature (shipped in v1.2.0, issue #52), which adds an optional `cache_tier` frontmatter field (L1–L4) that tells `/wiki-query` how eagerly to load a page during context build. The document states that pages without the field are treated as L3, so existing wikis keep working unchanged. It also lists live adopter pages and related references.

## Key Claims

- The feature was shipped in v1.2.0 under issue #52, per the document's status line.
- Pages without a `cache_tier` field are treated as L3 (on-demand), and existing wikis keep working byte-identically.
- L1 pages are read in full for every `/wiki-query`, with a soft budget of ≤ 5 k tokens combined.
- L2 pages have their first `## Summary` section pre-loaded, with a soft budget of ≤ 20 k tokens combined.
- L4 pages are never loaded unless explicitly named in the query.
- `/wiki-query` reads `wiki/index.md` and `wiki/overview.md` regardless of whether they carry the field.
- The `cache_tier_consistency` lint rule flags wasted L1 pages (0 inbound links), archived-but-hot L4 pages (≥ 3 inbound links), `status: archived` pages whose tier is not L4, invalid tier values, and L1 pools exceeding the 5 k budget.
- The document advises against promoting many pages to L1, recommends L3 for most pages, and suggests demoting to L4 rather than deleting.
- As of v1.1.0-rc8, the demo entities `Claude Code` (L1) and `Codex CLI` (L2) carry explicit tiers; project stubs are not committed and need `cache_tier` added after seeding.

## Key Quotes

> "Read every page with `cache_tier: L1` in full." — the core loading behavior for hot pages, which drives the token budget tradeoffs.

> "Demote rather than delete. When a page stops being relevant, tag it L4 instead of archiving." — the document's recommended lifecycle for stale pages.

## Connections

- [[Claude Code]] (entity) — demo entity page set to L1 as a flagship model entity whose current behavior queries always need
  - fact: The document assigns `cache_tier: L1` to the `Claude Code` demo entity page.
- [[Codex CLI]] (entity) — demo entity page set to L2 as a hot reference comparison point
  - fact: The document assigns `cache_tier: L2` to the `Codex CLI` demo entity page.
- [[Wiki Synthesis]] (concept) — the document concerns how pages are loaded at query time, not synthesis itself; no direct claim is made here
- [[Lint Rules]] (concept) — the `cache_tier_consistency` rule is described as a lint check in `/wiki-lint`
  - fact: The `cache_tier_consistency` rule checks tier validity, budget size, and consistency with `status: archived`.
- [[Frontmatter]] (concept) — `cache_tier` is an optional frontmatter field on wiki pages
  - fact: The `cache_tier` field is set in a page's YAML frontmatter, and absence means L3.
- [[Prompt Caching]] (concept) — the document references `docs/reference/prompt-caching.md` as a sibling covering Anthropic-level prompt cache control, distinct from these wiki tiers

## Contradictions

Not checked against existing wiki content.