---
title: "Configuration"
type: source
tags: [wiki-add, raw-doc, configuration, llmwiki-settings, synthesis-backends, document-chunking, sync-filters]
date: 2026-12-22
source_file: raw/docs/configuration/configuration.md
project: configuration
model: 
last_updated: 2026-12-22
---
## Summary

This document is the configuration guide for llmwiki, explaining each tuning option in `config.json`: filters, redaction, truncation, adapter settings, synthesis backend selection, the document chunk budget, CLI flags, `.llmwikiignore`, theme colors, and MCP tool timeouts. It is tagged as a raw doc added through `wiki-add` and carries no explicit draft or approval status.

## Key Claims

- `config.json` is gitignored so settings stay local, and the converter auto-loads it when present.
- With `redaction.redact_username: true`, the converter scrubs the real username from paths before writing to `raw/`; the default `false` keeps real paths.
- `filters.exclude_headless` defaults to true and skips automated or headless agent launches at ingest and synthesis.
- `filters.exclude_empty` defaults to true; `exclude_temp_cwd` defaults to false, so temp-directory sessions are kept unless enabled.
- `synthesis.backend` picks the writer for wiki pages: `dummy` (default), `ollama`, `claude`, or `cursor_cli`. The `--backend` flag overrides it for one run without writing `config.json`.
- Document chunk size is the backend's usable body budget, derived from `usable_body_chars` or `context_window_tokens` in a fixed order; documents are capped at 512 KiB.
- Claude calls default to lean mode, which strips tool schemas, MCP servers, skills, `CLAUDE.md`, and the agent system prompt; setting `lean: false` opts out.
- Synthesis is incremental, tracked by mtime in `llmwiki-state.json`; `--force` reruns everything.
- Downgrade protection means stub output is never written over a real page, even under `--force`; such pages are reported as `protected`. To re-synthesize a real page, the document says to delete it first.
- An unavailable backend does not fall back; the run aborts with an error.
- The old `agent` / `agent_delegate` backend was removed in v1.4.0.
- The document states there is no `sync --dry-run`; `add --dry-run` is the intake preview instead.
- Long-running MCP tools `wiki_add` and `wiki_sync` default to a 120-second timeout, overridable under `mcp.tool_timeouts`.

## Key Quotes

> "`config.json` is gitignored so your settings stay local. The converter auto-loads it if present." — explains where local settings live and how they are loaded.

> "`dummy` is the resolved default when `synthesis.backend` is unset (or a typo — unknown values warn and fall back)" — describes the default backend and its fallback behavior.

> "An unavailable backend does *not* fall back — the run aborts with an error." — contrasts with unknown-value handling, which warns and falls back.

## Connections

- [[llmwiki]] (entity) — the project whose configuration this document describes
  - fact: The document covers `config.json` settings, CLI flags, and adapter configuration for llmwiki.
- [[Adapters]] (concept) — the document configures adapters such as Obsidian and Codex CLI, and says the contrib `cursor_cli` and `cursor_ide` adapters only ingest transcripts into `raw/`.
- [[Wiki Synthesis]] (concept) — `synthesis.backend` selects the LLM that writes `wiki/sources/` pages, with per-engine settings.
  - fact: Synthesis is incremental, and `--force` reruns everything.
- [[Claude Code]] (entity) — the `claude` synthesis backend calls the `claude` CLI in lean mode by default.
- [[Ollama]] (entity) — a synthesis backend configured via `synthesis.ollama`, using a local model over HTTP.
- [[Cursor]] (entity) — the `cursor_cli` synthesis backend uses the Cursor Agent CLI, distinct from the contrib session adapters.
- [[Prompt Caching]] (concept) — the document does not discuss caching; omit a fact for this link.
- [[MCP Server]] (entity) — `wiki_add` and `wiki_sync` MCP tools have configurable timeouts under `mcp.tool_timeouts`.
- [[Lint Rules]] (concept) — not discussed in the document; omit.

## Contradictions

Not checked against existing wiki content.