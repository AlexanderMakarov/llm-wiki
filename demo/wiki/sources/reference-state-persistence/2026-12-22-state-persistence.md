---
title: "State persistence"
type: source
tags: [wiki-add, raw-doc, reference-state-persistence, mcp-telemetry, session-tokens, analytics-state, vault-persistence, llmwiki-state]
date: 2026-12-22
source_file: raw/docs/reference-state-persistence/state-persistence.md
project: reference-state-persistence
model: 
last_updated: 2026-12-22
---
## Summary

The document is a reference page describing where llmwiki stores durable counters, telemetry, and pipeline state inside a vault, with each file given a single role. It tabulates each vault file's path, role, writer, and readers, then describes the data flow between MCP append, compaction, and build, and lists which files are safe to delete. It is marked as a navigation-type docs shell page in its frontmatter and does not state any draft or unofficial status.

## Key Claims

- MCP server processes append one JSON line per tool call to a per-process file `usage/mcp-<pid>-<start>.jsonl`, so concurrent editors do not share a write lock; appends are best-effort and failures never break the call.
- `llmwiki usage --compact` is explicit (not automatic in the append path) and folds past-month JSONL into `usage/rollup.json` and per-day buckets into `usage/daily.json`, then deletes the compacted JSONL files.
- `llmwiki build` computes combined totals as rollup plus live JSONL not yet folded, and derives the daily series from folded days plus a live overlay without double-counting.
- `usage/rollup.json` and `usage/daily.json` are not safe to delete if lifetime MCP history or historical daily heatmaps are wanted; `usage/mcp-*.jsonl` files are safe to delete after compact.
- `llmwiki-state.json` holds sync mtimes, synth queue, cost estimate, pipeline snapshot, ops stage stamps, per-part failure outcomes, and quarantine; it should only be deleted when intentionally resetting the vault.
- `raw/sessions/*.md` is described as the immutable source layer that should not be deleted to fix analytics; the page says to re-sync or migrate instead.
- Regenerating `site/` is described as always safe because it is derived output.
- The page states that the pending review counters and the topic-graph knowledge counts are stored under `synth.pipeline`, with the topic counts updated by `llmwiki build` and preserved across `synth`.
- `.llmwiki/automation-status.json` records the scheduler unit, working directory, target vault, installation time, and legacy-adoption status, and doctor uses `installed_at` to distinguish a schedule that never ran from a newly set-up one.
- `sync.adapters` holds one freshness record per agent, merged on every non-dry-run sync; when a durable lookback is set, successful sync garbage-collects `sync.files` stamps older than the lookback without touching `raw/`.

## Key Quotes

> "Immutable source layer — do not delete to "fix" analytics; re-sync or migrate instead." — the page's guidance on `raw/sessions/*.md`, which it treats as the source of truth for session-side signal.

> "Append happens on every MCP tool call (best-effort; failures never break the call)." — the stated guarantee on the MCP write path.

## Connections

- [[llmwiki]] (entity) — the project whose vault files and CLI commands (`sync`, `synth`, `build`, `lint`, `usage`, `migrate`) this page documents
  - fact: The page states that `llmwiki build` reads `combined_totals()`, `daily.json`, and session frontmatter together when rendering Analytics.
- [[Claude Code]] (entity) — an agent that reads and writes the wiki over MCP; the page lists MCP server `wiki_*` tools as the writers of `usage/mcp-*.jsonl`
- [[MCP Server]] (entity) — the process that appends per-call telemetry to `usage/mcp-<pid>-<start>.jsonl`
  - fact: The page states that MCP telemetry never writes to `llmwiki-state.json`.
- [[Adapters]] (concept) — the agent-specific sources whose sessions feed `sync.adapters` freshness records and `cursor_cli` token data
  - fact: The page names `cursor_cli` as the adapter that reads the Cursor stop-hook JSONL and the usage API cache.
- [[Cursor]] (entity) — the editor whose optional stop hook writes `~/.cursor/llmwiki-cursor-token-events.jsonl` and whose usage API is cached under `usage/`
- [[Wiki Synthesis]] (concept) — the synth step whose queue, cost estimate, and pending review counters live in `llmwiki-state.json`
  - fact: The page states that `topic_entities`, `topic_concepts`, and `topic_other` are preserved across `synth`.
- [[Static Site]] (concept) — the generated `site/` output and the `site/session-tokens.js` and `site/llmwiki-state.js` sidecars that Analytics and Home read
  - fact: The page states that regenerating `site/` is always safe because it is derived output.
- [[Prompt Caching]] (concept) — not mentioned in this document; omitted

## Contradictions

Not checked against existing wiki content.