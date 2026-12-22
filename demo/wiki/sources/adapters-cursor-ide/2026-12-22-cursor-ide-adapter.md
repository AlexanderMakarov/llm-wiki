---
title: "Cursor IDE adapter"
type: source
tags: [wiki-add, raw-doc, adapters-cursor-ide, cursor-ide-adapter, composer-ingest, cursor-state-vscdb, session-sync-filters, project-slug-derivation]
date: 2026-12-22
source_file: raw/docs/adapters-cursor-ide/cursor-ide-adapter.md
project: adapters-cursor-ide
model: 
last_updated: 2026-12-22
---
## Summary

This document is the reference page for the `cursor_ide` source adapter in llmwiki, which ingests Cursor IDE Composer threads from the global `state.vscdb` SQLite database. It covers the data locations per platform, how to enable and run the adapter, headless-session filtering, project slug derivation, and configuration keys. The page labels its status as "Production."

## Key Claims

- The adapter reads Composer threads from the global `state.vscdb` file, with platform-specific paths for macOS, Linux, and Windows.
- Each Composer thread is one sync session, and archived threads are still ingested under the same `composerId`.
- With `filters.exclude_headless` at its default (true), threads where `composerHeaders.isSubagent = 1` are skipped; user-facing Composer chats remain eligible.
- When `workspaceId` is present, the project slug is `cursor-<first-12-chars>`, the same form used by `cursor_cli`.
- The document states that Agent CLI directory names under `~/.cursor/chats/` may differ from IDE workspace hashes on some installs, and that full cross-adapter project merge is tracked in issue #126.
- `global_db` is optional, and a legacy `adapters.cursor` block is still read if `adapters.cursor_ide` is absent.
- The alias `cursor` still resolves for the CLI and old configs.

## Key Quotes

> "Each Composer thread is one sync session (non-file `SessionRef`). Archived threads are still ingested under the same `composerId`." — establishes the session granularity the adapter uses.

> "With `filters.exclude_headless` (default **true**), threads with `composerHeaders.isSubagent = 1` (agents spawned from a parent Composer) are skipped." — defines the default headless-session exclusion.

## Connections

- [[cursor-cli]] is not an existing topic; see [[Cursor]] (entity) — the page points readers to the separate Cursor Agent CLI adapter for `~/.cursor/chats/` sessions.
  - fact: The document directs Agent CLI sessions under `~/.cursor/chats/` to the separate `cursor_cli` adapter.
- [[Cursor]] (entity) — the editor whose Composer threads this adapter ingests.
  - fact: The adapter reads Composer threads from Cursor IDE's global `state.vscdb` database.
- [[Adapters]] (concept) — `cursor_ide` is a source adapter that ingests sessions into the wiki vault.
  - fact: The adapter is listed in `llmwiki adapters` and `configure-sources` under the name `cursor_ide`.
- [[llmwiki]] (entity) — the project whose sync pipeline runs this adapter.
  - fact: Bare `llmwiki sync` includes `cursor_ide` once it is enabled through `configure-sources`.

## Contradictions

Not checked against existing wiki content.