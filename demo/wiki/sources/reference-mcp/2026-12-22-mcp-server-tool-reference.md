---
title: "MCP server — tool reference"
type: source
tags: [wiki-add, raw-doc, reference-mcp, mcp-server, wiki-tools, llmwiki-cli, wiki-search, tool-timeouts]
date: 2026-12-22
source_file: raw/docs/reference-mcp/mcp-server-tool-reference.md
project: reference-mcp
model: 
last_updated: 2026-12-22
---
## Summary

This reference page documents the six production tools of the llmwiki MCP server (`python3 -m llmwiki.mcp`), which exposes them over stdio JSON-RPC 2.0 so agents can search, read, lint, sync, export, and add to a wiki. It covers each tool's arguments, defaults, and budgets, plus a migration table from retired tool names. The page is a navigation/reference document in the project's docs; it states no draft or unofficial status.

## Key Claims

- The MCP server exposes six production tools: `wiki_search`, `wiki_read_page`, `wiki_health`, `wiki_sync`, `wiki_export`, and `wiki_add`.
- `wiki_search` dispatches by `mode`, with `match` as default; supplying `question` alone implies extract mode.
- The site's `⌘K` palette Wiki group uses the same matching rules and 200-page / 200-matching-line caps as `wiki_search` `mode=match`, but never scans `raw/sessions/` and searches the corpus as of the last build.
- `wiki_sync` is dry-run by default; writing requires both `dry_run: false` and `confirm: true`.
- `wiki_add` defaults to writing raw docs and rebuilding the site, and does not synthesize `wiki/sources/` unless `synthesize` is true.
- `wiki_add` and `wiki_sync` default to a 120-second wall-clock budget, overridable via `mcp.tool_timeouts`; a timed-out add returns a running `operation_id` instead of failing.
- Retired tools (e.g. `wiki_query`, `wiki_lint`) have no alias stubs; calling them returns an unknown-tool error.

## Key Quotes

> "There are **no alias stubs** — calling a retired name returns an unknown-tool error." — the page states retired tool names are not kept as aliases.

> "Do not decide from the vault filesystem." — the page's instruction for polling an add that timed out, directing callers to use the operation id rather than inspecting files.

## Connections

- [[llmwiki]] (entity) — the project whose MCP server this page documents
  - fact: The MCP server is run as `python3 -m llmwiki.mcp` and its tools are implemented in `llmwiki/mcp/server.py`.
- [[MCP Server]] (entity) — the Model Context Protocol server this page describes
  - fact: The server exposes six production tools over stdio using JSON-RPC 2.0.
- [[Claude Code]] (entity) — one of the MCP clients the page says can connect
  - fact: The page lists Claude Code among clients that can connect to the server.
- [[Cursor]] (entity) — another MCP client named in the page
  - fact: The page lists Cursor among clients that can connect to the server.
- [[Codex CLI]] (entity) — another MCP client named in the page
  - fact: The page lists Codex among clients that can connect to the server.
- [[Wiki Synthesis]] (concept) — the synthesis step that `wiki_add` can opt into via `synthesize`
- [[Adapters]] (concept) — the ingestion path that `wiki_add` and `wiki_sync` feed into
- [[Static Site]] (concept) — the `site/` export and site rebuild that `wiki_add` and `wiki_export` rely on
- [[Wikilinks]] (concept) — the wiki link format the search and read tools operate over
- [[Lint Rules]] (concept) — the checks run by `wiki_health`
- [[Prompt Caching]] (concept) — not discussed in this document

## Contradictions

Not checked against existing wiki content.