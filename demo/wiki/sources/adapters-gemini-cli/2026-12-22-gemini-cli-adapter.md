---
title: "Gemini CLI adapter"
type: source
tags: [wiki-add, raw-doc, adapters-gemini-cli, session-adapter, llmwiki-adapters, session-history-ingest]
date: 2026-12-22
source_file: raw/docs/adapters-gemini-cli/gemini-cli-adapter.md
project: adapters-gemini-cli
model: 
last_updated: 2026-12-22
---
## Summary

This document describes the `gemini_cli` adapter in llmwiki, which reads Gemini CLI session history from several candidate directories and converts it for the wiki. It covers the paths searched, how project slugs are derived, supported schema versions, config override, test commands, and a synthetic fixture. The page is labeled "Production (v0.5)" and tracked under issue #38.

## Key Claims

- The adapter searches three roots: `~/.gemini/` (primary), `~/.config/gemini/` (XDG config), and `~/.local/share/gemini/` (XDG data).
- It discovers `.jsonl` files plus `chat-*.json` and `session-*.json` files, the latter being Gemini CLI's JSON export format.
- The project slug is the first directory under the root, lowercased and prefixed with `gemini-`; files directly in the root get slug `gemini-root`.
- Only schema version `v1` is listed as supported.
- Roots can be overridden under `adapters.gemini_cli.roots` in `config.json`.
- The document lists a test command that checks `gemini_cli` availability via `python3 -m llmwiki adapters` and a pytest run filtered to `gemini`.
- A minimal synthetic fixture at `tests/fixtures/gemini_cli/minimal.jsonl` holds one turn with a Bash tool call, for converter round-trip testing.

## Key Quotes

> "Uses the first directory under the root, lowercased and prefixed with `gemini-`" — defines the project slug rule the adapter applies.

> "Files directly in the root get slug `gemini-root`." — the fallback slug for root-level session files.

## Connections

- [[llmwiki]] (entity) — the project that contains this adapter
  - fact: The adapter lives in the `llmwiki.adapters.contrib.gemini_cli` module.
- [[Adapters]] (concept) — this page documents one contrib source adapter
  - fact: The adapter is listed as available through `python3 -m llmwiki adapters` and is configured under `adapters.gemini_cli` in `config.json`.
- [[Gemini CLI]] (entity) — the agent whose session history this adapter reads
  - fact: The adapter reads session history stored under `~/.gemini/`, `~/.config/gemini/`, and `~/.local/share/gemini/`.
- [[Frontmatter]] (concept) — not directly discussed beyond the source's metadata

## Contradictions

Not checked against existing wiki content.