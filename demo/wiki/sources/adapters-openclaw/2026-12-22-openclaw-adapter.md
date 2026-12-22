---
title: "OpenClaw adapter"
type: source
tags: [wiki-add, raw-doc, adapters-openclaw, openclaw-adapter, session-transcripts, jsonl-ingest, llmwiki-sync, config-roots]
date: 2026-12-22
source_file: raw/docs/adapters-openclaw/openclaw-adapter.md
project: adapters-openclaw
model: 
last_updated: 2026-12-22
---
## Summary

This document is a navigation page for the OpenClaw adapter in the llmwiki project. It describes where the adapter reads `.jsonl` session transcripts from the OpenClaw agent gateway, which layouts and files it accepts or skips, how to configure search roots, and where the code and tests live. It states that all OpenClaw sessions are treated as not headless, so the `filters.exclude_headless` setting does not skip them.

## Key Claims

- The adapter reads `.jsonl` transcripts from the OpenClaw native store under `~/.openclaw/agents/`, and is distinct from the OpenCode adapter.
- Bare `llmwiki sync` runs the adapter when configured roots exist, either the native path or a vault inbox at `<vault>/.openclaw-sessions-inbox`.
- Two layouts are accepted under each root: `<agent>/sessions/<uuid>.jsonl` (native install) and `<agent>/<uuid>.jsonl` (vault inbox mirror).
- Files matching `*.trajectory.jsonl`, `*.checkpoint.*.jsonl`, or located under a `_quarantine/` directory are skipped.
- Search roots can be overridden with `adapters.openclaw.roots` in `config.json`.
- Only `type == "message"` rows become conversation turns; user `content` lists are flattened to strings.
- All OpenClaw sessions are treated as not headless, and `filters.exclude_headless` does not skip them.
- Output is written to `raw/sessions/<YYYY-MM-DDTHH-MM>-openclaw-<agent>-<slug>.md`, with project slug `openclaw-<agent>`.

## Key Quotes

> "All OpenClaw sessions are treated as not headless. `filters.exclude_headless` does not skip them." — the headless-filter exception that applies to this adapter.

> "Point `roots` at a vault inbox when transcripts are mirrored there instead of `~/.openclaw/agents`." — guidance for mirrored transcript setups.

## Connections

- [[llmwiki]] (entity) — the project whose adapter this page documents
  - fact: The OpenClaw adapter is one of the source adapters that ingest session logs into the llmwiki vault.
- [[Adapters]] (concept) — the pluggable source adapter system this page describes one instance of
  - fact: The page documents the `openclaw` adapter, including its config key `adapters.openclaw.roots` and its enable command `--adapter openclaw`.
- [[Claude Code]] (entity) — not referenced in this document; omit unless needed for context
- [[Wiki Synthesis]] (concept) — output sessions are written as raw files that feed the wiki pipeline
  - fact: The adapter writes raw session files to `raw/sessions/` using the `openclaw-<agent>` project slug.

## Contradictions

Not checked against existing wiki content.