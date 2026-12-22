---
title: "Site file contract (static reader data)"
type: source
tags: [wiki-add, raw-doc, reference-reader-api, static-site-output, search-index, documents-tree, llms-txt]
date: 2026-12-22
source_file: raw/docs/reference-reader-api/site-file-contract-static-reader-data.md
project: reference-reader-api
model: 
last_updated: 2026-12-22
---
## Summary

This reference page defines the files that `llmwiki build` writes under `site/`, along with the shapes of the search index, document catalog, and logical-document identity. It states that llmwiki ships a static site only, with no HTTP API process today. It also says the filename's "reader-api" wording is historical (#116), and that the `/api/v1` routes are a preview of a possible future wrapper, not shipped behavior.

## Key Claims

- The site is consumed as files on disk; the page says every listed path is a file, not a live endpoint.
- The build writes HTML pages, JSON and `.js` sidecars for search and the Documents tree, `llms.txt`, `llms-full.txt`, `graph.jsonld`, `manifest.json`, sitemap, RSS, and `robots.txt`.
- Browsers block `fetch()` of sibling `.json` from `file://`, so interactive pages also load matching `.js` sidecars; serving over a local HTTP server is described as optional.
- Files sharing a base slug in one `raw/docs/` folder (`runbook.md`, `runbook-01.md`, …) form one logical document.
- Non-canonical part URLs are stub pages that redirect to `#part-NN` on the canonical unified page; sibling `.md` part copies are kept for provenance and download.
- Search-index `type: "document"` entries, `documents-tree.json` leaves, and canonical document URLs must share identity (`id`, title, href).
- The `/api/v1/*` bootstrap, article, search, and sync routes are described as a preview that "does not exist in the package today."
- Data-model invariants include UTC ISO-8601 timestamps with `Z`, `cache_tier` in `L1`–`L4` (missing treated as `L3`), `lifecycle` values, and `confidence` in `[0, 1]`.

## Key Quotes

> "There is no llmwiki HTTP API process today." — the basis for treating every listed path as a static file rather than an endpoint.

> "Browsers block `fetch()` of sibling `.json` from `file://`, so interactive pages also load the matching `.js` sidecars." — explains why `.js` duplicates of JSON payloads exist.

## Connections

- [[llmwiki]] (entity) — the tool whose `build` step produces the `site/` files described here
  - fact: `llmwiki build` writes the files under the vault's `site/` root.
- [[Static Site]] (concept) — the static browsable output this page specifies
  - fact: llmwiki ships a static site only; there is no llmwiki HTTP API process today.
- [[Wikilinks]] (concept) — the data invariant that wikilinks resolve to slugs, not URLs
  - fact: `[[Karpathy]]` resolves to the slug `"Karpathy"`, and the client resolves it via the index.

## Contradictions

Not checked against existing wiki content.