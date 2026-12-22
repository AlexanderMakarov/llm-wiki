---
title: "Codex CLI adapter"
type: source
tags: [wiki-add, raw-doc, adapters-codex-cli, session-transcripts, token-usage, redaction]
date: 2026-12-22
source_file: raw/docs/adapters-codex-cli/codex-cli-adapter.md
project: adapters-codex-cli
model: 
last_updated: 2026-12-22
---
## Summary

This document is a reference page for the Codex CLI adapter in llmwiki, marked with status "Production." It covers where Codex session transcripts are read from, how project slugs are derived, which schema versions are supported, how headless sessions are filtered, how token usage is captured, and how to configure, test, and use the adapter. The page is a source document added to the wiki under the `adapters-codex-cli` project.

## Key Claims

- The adapter reads Codex session `.jsonl` files from `~/.codex/sessions/` and `~/.codex/projects/`, and checks both roots; the roots can be overridden with `adapters.codex_cli.roots` in `config.json`.
- It is a core adapter, included on a bare `llmwiki sync` when either root exists, with no `--adapter` flag required.
- The project slug comes from the basename of the first `session_meta` record's `cwd` (lowercased, spaces replaced by dashes); if `cwd` is missing, the parent directory name is used.
- Supported schema versions are `v0.x` and `v1.0`; Codex-native record types are normalized into the shared Claude-style format.
- `filters.exclude_headless` (default on) applies to Codex, but Codex has no verified automation-launch markers, so its sessions are treated as not headless.
- Token usage is taken from the last cumulative `token_count` snapshot; per-turn deltas are summed once only when totals are absent.
- `model_context_window` and `rate_limits` are explicitly not counted as Tokens; sessions without measurable `token_count` fields stay missing rather than being recorded as zero.
- Redaction matches Claude Code's behavior, with optional Codex-specific patterns added via `redaction.extra_patterns`.

## Key Quotes

> "Codex has **no verified automation-launch markers** in the store today, so Codex sessions are treated as **not** headless." — explains why the headless filter does not exclude any Codex sessions at present.

> "Sessions without measurable `token_count` fields stay missing — they are never written as measured zero." — states the page's rule against recording unmeasured usage as zero.

## Connections

- [[Claude Code]] (entity) — the page says Codex redaction matches Claude Code's, and its converter uses a Claude-style shared format.
  - fact: Redaction for Codex is the same as for Claude Code, including API key, token, and email scrubbing.
- [[Codex CLI]] (entity) — the subject of this page: OpenAI's terminal coding agent whose session transcripts the adapter reads.
  - fact: Codex session transcripts are stored as `.jsonl` under `~/.codex/sessions/` and `~/.codex/projects/`.
- [[Adapters]] (concept) — this page documents the Codex CLI adapter, a core adapter in the llmwiki adapter system.
  - fact: The adapter is included on a bare `llmwiki sync` when either Codex root exists.
- [[Prompt Caching]] (concept) — the token capture maps cache read and cache write input counts into the Tokens buckets.
  - fact: Cache creation and cache read counts are mapped into the shared Analytics Tokens buckets, and cache subsets are not double-counted as input.
- [[llmwiki]] (entity) — the project containing this adapter and its configuration.
  - fact: Token capture and session tokens are configured and backfilled with `llmwiki migrate session-tokens`.

## Contradictions

Not checked against existing wiki content.