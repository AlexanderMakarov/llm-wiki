---
title: "Prompt caching + batch API"
type: source
tags: [wiki-add, raw-doc, reference-prompt-caching, llmwiki-synth-estimate, model-pricing, anthropic-batch-api]
date: 2026-12-22
source_file: raw/docs/reference-prompt-caching/prompt-caching-batch-api.md
project: reference-prompt-caching
model: 
last_updated: 2026-12-22
---
## Summary

This document describes llmwiki's prompt caching and cost estimation. It explains why the stable prompt prefix (schema, index, overview) is marked for caching, shows how `CachedPrompt` and `build_messages` assemble a cached message, and documents `llmwiki synth --estimate` output and its heuristic accuracy. It is a reference page with a status note stating that llmwiki has no Anthropic HTTP backend and synthesis runs through the `claude` or Cursor CLI, or Ollama.

## Key Claims

- The cache header (`cache_control: { type: "ephemeral" }`) is placed on the last block to be cached, so the prefix always comes before the dynamic suffix.
- The document states that cached prefix reads are billed at the `cached_input` rate, described as 10% of the fresh `input` rate.
- The document cites sage-wiki reporting 50–90% savings on bulk ingest with this pattern.
- `--estimate` never calls the API; it uses a `char / 4` token heuristic and the `MODEL_PRICING` rate table, and the document says to treat it as ±20%.
- Anthropic's minimum cache size is stated as 1,024 tokens; below that, `--estimate` prints a warning that the savings estimate is best-case only.
- The Anthropic `message_batches` helpers and `.llmwiki-batch-state.json` were removed in v1.4.0, and `sync --batch` never shipped.
- Rates are loaded from `llmwiki/model_pricing.csv` and should be updated when Anthropic publishes new ones.

## Key Quotes

> "Treat it as ± 20 %; the real numbers come back in `usage` on each response." — the document's stated accuracy bound for the estimator.

> "There is none. The Anthropic `message_batches` helpers and the `.llmwiki-batch-state.json` path were removed in v1.4.0, and `sync --batch` never shipped." — the batch-submission section's status statement.

## Connections

- [[llmwiki]] (entity) — the project whose cache helpers, estimator, and rate card the document describes
  - fact: `llmwiki/cache.py` holds the cache-block helpers, the token estimator, and the rate card used by `llmwiki synth --estimate`.
  - fact: llmwiki has no Anthropic HTTP backend; synthesis runs through the `claude` or Cursor CLI, or Ollama (`synthesis.backend`).
- [[Prompt Caching]] (concept) — the document's main subject: caching the stable prompt prefix during synthesis
- [[Wiki Synthesis]] (concept) — the per-source synthesis requests whose shared prefix is cached
  - fact: Each `/wiki-sync` and `/wiki-ingest` bundles the same stable prefix with every source file sent for summarization.
- [[Ollama]] (entity) — named in the document as one of the synthesis backends
- [[Claude Code]] (entity) — the `claude` CLI is named in the document as a synthesis path
- [[Cursor]] (entity) — the Cursor CLI is named in the document as a synthesis path

## Contradictions

Not checked against existing wiki content.