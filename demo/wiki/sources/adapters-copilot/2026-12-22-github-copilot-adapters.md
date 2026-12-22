---
title: "GitHub Copilot adapters"
type: source
tags: [wiki-add, raw-doc, adapters-copilot, copilot-chat-adapter, vs-code-chat-sessions, session-ingestion]
date: 2026-12-22
source_file: raw/docs/adapters-copilot/github-copilot-adapters.md
project: adapters-copilot
model: 
last_updated: 2026-12-22
---
## Summary

The document describes two GitHub Copilot adapters in llmwiki, a Production (v0.6) feature tracked by issue #93: `copilot_chat` for the VS Code Copilot Chat extension and `copilot_cli` for the Copilot CLI. It covers where each adapter reads session files, how project slugs are derived, which schema versions are supported, and how roots are configured. The page is a reference doc for the adapters, not a release note.

## Key Claims

- The Copilot Chat adapter reads `chatSessions/*.jsonl` and `chatSessions/*.json` files under each VS Code `workspaceStorage/<hash>` directory.
- The Chat adapter checks 9 default roots: 3 platforms (macOS, Linux, Windows) times 3 editor variants (Code, Code - Insiders, VSCodium).
- Chat project slugs are made by truncating the workspace hash to 12 characters and prefixing `copilot-`.
- The CLI adapter reads `~/.copilot/session-state/<session-id>/events.jsonl`.
- If `COPILOT_HOME` is set, the CLI adapter adds `$COPILOT_HOME/session-state/` as an extra root.
- CLI project slugs use the session-id directory name directly.
- Both adapters list `SUPPORTED_SCHEMA_VERSIONS = ["v1"]`.
- `copilot_chat` and `copilot_cli` are the canonical registry names; `copilot-chat` and `copilot-cli` are kept only as back-compat aliases for existing configs (#626).
- Roots can be overridden per adapter in `config.json` under `adapters`.

## Key Quotes

> "The adapter checks all three platforms and three editor variants (Code, Code - Insiders, VSCodium)." — states the scope of the Chat adapter's default root search.

> "`copilot-chat` is kept as a back-compat alias for existing configs (#626)." — clarifies that the hyphenated names are legacy aliases, not the canonical names.

## Connections

- [[Claude Code]] (entity) — not mentioned in this document.
- [[Adapters]] (concept) — both modules are llmwiki adapters that ingest external session data.
- [[llmwiki]] (entity) — the project that ships these two adapters.
- [[Frontmatter]] (concept) — not discussed in this document.

## Contradictions

Not checked against existing wiki content.