---
title: "ChatGPT adapter"
type: source
tags: [wiki-add, raw-doc, adapters-chatgpt, chatgpt-export, conversation-ingestion, llmwiki-adapters, sessions-config]
date: 2026-12-22
source_file: raw/docs/adapters-chatgpt/chatgpt-adapter.md
project: adapters-chatgpt
model: 
last_updated: 2026-12-22
---
## Summary

This document is a navigation page for the ChatGPT adapter in the llmwiki project. It explains how the adapter reads a ChatGPT `conversations.json` export, how to enable it through `sessions_config.json`, where output is written, and known gotchas. The adapter is opt-in (`default: no`) because the export path is user-chosen. The page is marked `docs_shell: true` with type `navigation`.

## Key Claims

- The adapter ingests a single `conversations.json` exported from ChatGPT's Settings → Data Controls → Export Data.
- It linearises only the active chain of each conversation's parent→children `mapping` tree, so dead branches are excluded.
- It extracts `role` and `text` per node and skips tool and system nodes.
- Output is written as markdown under `raw/sessions/chatgpt/`, named `<YYYY-MM-DDTHH-MM>-chatgpt-<slug>.md`.
- The adapter is enabled by setting `"enabled": true` and `conversations_json` in `sessions_config.json`; if `enabled` is omitted the adapter stays silent because no default export path is known.
- Re-exporting overwrites `conversations.json`; the state file handles idempotency for unchanged conversations on re-sync.
- Image and audio modalities are dropped; only text turns are kept. The page notes that inlining transcribed audio could come in a future PR.
- Source files can exceed 100 MB, and the first sync may take a minute.

## Key Quotes

> "Opt-in — the adapter is marked `is_ai_session = True` but **`default: no`** because the source file lives in a user-chosen path." — explains why the adapter is not enabled by default.

> "If `enabled` is omitted the adapter stays silent (AI-session-opt-in rule from #326 doesn't apply because the default `conversations_json` path is unknown — we need explicit opt-in)." — the reason the adapter requires explicit enablement.

## Connections

- [[Adapters]] (concept) — the ChatGPT adapter is one of the pluggable source adapters that ingest sources into the wiki vault.
  - fact: The page describes the ChatGPT adapter as ingesting ChatGPT conversations "alongside Claude Code / Codex / Cursor sessions."
- [[llmwiki]] (entity) — the project that hosts this adapter, with code at `llmwiki/adapters/contrib/chatgpt.py`.
  - fact: The adapter's code lives at `llmwiki/adapters/contrib/chatgpt.py`, with tests at `tests/adapters/contrib/test_chatgpt.py`.
- [[Claude Code]] (entity) — named as one of the agent session sources the ChatGPT conversations are meant to sit alongside.
- [[Codex CLI]] (entity) — named alongside the ChatGPT adapter as a session source.
- [[Cursor]] (entity) — named alongside the ChatGPT adapter as a session source.

## Contradictions

Not checked against existing wiki content.