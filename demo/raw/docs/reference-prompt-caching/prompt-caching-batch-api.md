---
title: "Prompt caching + batch API"
slug: prompt-caching-batch-api
project: reference-prompt-caching
type: source
tags: [wiki-add, raw-doc]
date: 2026-12-22
source: "docs/reference/prompt-caching.md"
content_sha256: d8448b2fbcf397ed29399b9932724ab47364159c36e8a96aa12007b6992db349
---

# Prompt caching + batch API

> Status: `llmwiki/cache.py` holds the cache-block helpers, the token estimator, and the rate card that `llmwiki synth --estimate` uses. llmwiki has no Anthropic HTTP backend: synthesis runs through the `claude` or Cursor CLI, or Ollama (`synthesis.backend`).

## Why cache prompts?

Every `/wiki-sync` and `/wiki-ingest` bundles the same stable prefix
with every source file it asks the model to summarize:

- The `CLAUDE.md` schema (~3 k tokens)
- The current `wiki/index.md` (grows with the wiki)
- The current `wiki/overview.md`

On a 500-page wiki that prefix is ≈ 30 k tokens **per request**. Marking
the prefix with `cache_control: { type: "ephemeral" }` tells Anthropic
to cache it server-side; subsequent calls pay the `cached_input` rate
(10 % of the fresh `input` rate) instead of the full input rate.

sage-wiki reports **50–90 % savings** on bulk ingest with this pattern.

## Build a cached prompt

```python
from llmwiki.cache import CachedPrompt, build_messages

prompt = CachedPrompt(
    stable_prefix=claude_md_schema + current_index + current_overview,
    dynamic_suffix=session_body,
)

messages = build_messages(prompt)
# [
#   {
#     "role": "user",
#     "content": [
#       {"type": "text", "text": "...schema + index + overview...",
#        "cache_control": {"type": "ephemeral"}},
#       {"type": "text", "text": "...session body..."},
#     ],
#   },
# ]
```

The cache header lives on the *last* block you want cached, so
`make_cached_block()` always puts the prefix before the dynamic suffix.

## Estimate cost before you spend

```
$ llmwiki synth --estimate
627 new sessions, prefix 3,944 tok
Model: claude-sonnet-4-6 (first write)
  Prefix:   3,944 tok  $0.0148
  Fresh:    1,274 tok  $0.0038
  Output:   1,000 tok  $0.0150
  Total:                $0.0336
  + 626 subsequent sessions (cache hit):  $17.9484

Batch total: $17.9820 (model claude-sonnet-4-6)
```

`--estimate` never calls the API — it uses the `char / 4` heuristic
from `estimate_tokens()` and the rate table in `MODEL_PRICING`. Treat
it as ± 20 %; the real numbers come back in `usage` on each response.

If the prefix is below Anthropic's minimum cache size (1 024 tokens),
`--estimate` prints a warning:

```
warning: prefix is 400 tok (< 1024 min) — Anthropic will not cache it;
savings estimate is best-case only.
```

## Batch submission

There is none. The Anthropic `message_batches` helpers and the `.llmwiki-batch-state.json` path were removed in v1.4.0, and `sync --batch` never shipped. Cost estimates use `model_pricing.csv` via `llmwiki synth --estimate`.

## Rate card

`MODEL_PRICING` in `llmwiki/cache.py` loads `llmwiki/model_pricing.csv` (USD per 1 M tokens: `input`, `cached_input`, `cache_write`, `output`, plus model aliases). These are the rates `estimate_cost()` uses. Update the CSV when Anthropic publishes new ones.

## What's still historical (pre-1.4)

- Write-through updating of rates now lives in `model_pricing.csv`.

See #50 for the original tracking issue.
