---
title: "Synthesis cost — what you pay per page, and why"
type: source
tags: [wiki-add, raw-doc, reference-synthesis-cost, llm-pricing, prompt-caching, claude-cli, lean-flags]
date: 2026-12-22
source_file: raw/docs/reference-synthesis-cost/synthesis-cost-what-you-pay-per-page-and-why.md
project: reference-synthesis-cost
model: 
last_updated: 2026-12-22
---
## Summary

The document is a reference page for `llmwiki synth` explaining what each source-page synthesis call costs, which parts of the bill are task data versus overhead, and why the shipped defaults (lean CLI flags, Sonnet model, vocabulary size, document chunk budget) were chosen. It reports measured figures from the `claude -p` JSON `usage` block and includes a recipe to reproduce them. It describes itself as measured against the real prompt on the stated dates and models, and it notes that `--estimate` figures are approximate (±20%).

## Key Claims

- `llmwiki synth` bills one amortised known-names ask per run (LLM backends only) plus one ask per queued source page; harvest and promote add none.
- Output tokens, including hidden reasoning tokens, are billed at about 5x the input rate, and cache writes cost more than fresh input.
- With default `claude -p` configuration, about 95% of input for a trivial prompt is agent scaffolding (35,081 tokens bare versus 700 with lean flags).
- With lean flags, one demo page cost $0.042 versus $0.369 without (about 9x cheaper); across 29 vault pages the lean mean was $0.0763/page, and the page recommends budgeting about $0.08/page.
- Moving the template into the system prompt enables cache reads; the page reports about 25% off steady-state cost, with the page body remaining uncacheable.
- Lean mode is on by default and is disabled only by an explicit `claude_lean: false`; a missing or malformed value keeps it on.
- Sonnet is the default model because Haiku produced weaker `Connections` (incidental links, lowercase coined pages, missed the project entity) while summaries were comparable; with Haiku, extended thinking must be disabled (`MAX_THINKING_TOKENS=0`) to realize most of the savings.
- `--estimate` prices per page with no shared cache and uses a chars-per-token heuristic; the page reports the modelled figure ran about 10% under the measured one on one corpus.
- Documents are stored whole (up to 512 KiB) and split into chunks by the backend's usable body budget, one call per chunk, with every extra call re-paying the fixed prompt cost.
- The site overview call uses `synthesis.overview_model`, defaulting to `haiku`, and is skipped for `dummy` or unavailable backends.

## Key Quotes

> "Output is the expensive direction — roughly 5x input per token." — explains why reasoning tokens dominate cost decisions.

> "~95% of the input bill is scaffolding the task cannot use." — the basis for enabling lean flags by default.

> "`--tools` is variadic, so its empty-string value must be followed by another `--flag`" — the argv order is load-bearing and pinned by a test.

> "Bad links compound." — why Connections quality matters more than its share of tokens.

## Connections

- [[llmwiki]] (entity) — the project whose `synth` command and backends this page documents
  - fact: `llmwiki synth` bills one amortised known-names ask per run plus one ask per queued source page.
- [[Adapters]] (concept) — source adapters whose ingested pages are the input to synthesis
- [[Wiki Synthesis]] (concept) — the LLM step this page prices
  - fact: The synthesis prompt is about 2,100 tokens, with a session body capped at 8 KB.
- [[Claude Code]] (entity) — the `claude` CLI used as a synthesis backend, run with lean flags
  - fact: Lean flags remove built-in tool schemas, MCP tool definitions, the skill listing, settings and `CLAUDE.md` discovery, and the full agent system prompt.
- [[Ollama]] (entity) — alternative synthesis backend that reuses its KV cache for the stable prompt prefix
  - fact: The Ollama backend places the stable half in the `system` field of `/api/generate`, with no billing for KV-cache reuse.
- [[Cursor]] (entity) — Cursor Agent CLI backend, priced with the same static rate card
  - fact: Cursor Agent CLI estimates use the same static rate card, not live Agent CLI billing.
- [[Prompt Caching]] (concept) — the cache-placement mechanism that makes the stable prompt half cheap on repeat calls
  - fact: The stable half of the template is placed in the system prompt, which the CLI reuses across invocations, yielding cache reads of 4,642 tokens on page 2 onward.
- [[Lint Rules]] (concept) — not linked by this text; omitted

## Contradictions

Not checked against existing wiki content.