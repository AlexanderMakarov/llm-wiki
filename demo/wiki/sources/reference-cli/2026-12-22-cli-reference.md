---
title: "CLI reference"
type: source
tags: [wiki-add, raw-doc, reference-cli, llmwiki-cli, cli-reference, wiki-lifecycle, synth-pipeline, migrations]
date: 2026-12-22
source_file: raw/docs/reference-cli/cli-reference.md
project: reference-cli
model: 
last_updated: 2026-12-22
---
## Summary

This page is the CLI reference for the `llmwiki` tool. It documents every subcommand (ingest, synthesis, candidate review, publishing, linting, migrations, and automation) with flags, examples, expected output, and exit codes. The page states that it is generated against the live argparse tree and that undocumented flags will fail a guardrail test. It is a navigation page within the docs shell, not a policy or specification of external behaviour.

## Key Claims

- Canonical daily loop is ingest (`sync` / `add`), then summarise (`synth`), review candidates, then publish (`build`); `synth` does not rebuild the site.
- `add` writes raw Markdown under `raw/docs/` and does not synthesize `wiki/sources/` unless `--synthesize` is passed; a converted document is capped at 512 KiB and larger ones are rejected with nothing written.
- `remove` cascades a deletion to derived artifacts, but archives a curated page only when it had `sources:` and has none left; archived topics are settled in the dismissal ledger so `synth` and `candidates` will not re-propose them.
- `synth` runs sources and candidate harvest by default; the candidate harvest itself makes no LLM call, while the known-names preparation step is one LLM call at the start of a sources pass when a real backend is configured.
- `synth --estimate` writes pending and estimate state into `llmwiki-state.json`, judging pending by file modification times.
- `doctor` defaults to a heal loop; `--check` and `--dry-run` are diagnose-only, and exit code `1` is returned only for `error` or `warning` findings.
- `install-automation` defaults to the ingest-only job; the Maintain job sends session text to a configured AI provider, and the installer validates the cron schedule before writing units.
- Exit code `75` signals a backend usage-limit stop with work deferred, not a failure; exit `130` signals Ctrl+C.
- Usage telemetry is stored per MCP server process and can be opted out with `LLMWIKI_MCP_TELEMETRY=0`; `caller_source` records how the calling project was attributed.
- Multiple migrations are one-time, named, and do not run by default; each is previewable with `--dry-run` where supported.

## Key Quotes

> "If a command isn't listed here it isn't shipping." — the page's stated scope rule for what the CLI supports.

> "`synth` does not rebuild the site; run `build` afterwards when Home / Analytics should refresh." — the page's instruction on post-synthesis publishing.

> "Ingest only … Never contacts an AI provider — free." — the document's description of the default automation job's cost.

## Connections

- [[llmwiki]] (entity) — the CLI tool this reference documents.
  - fact: The page states it is generated against the live argparse tree and that a flag added without documentation will fail the guardrail test.
- [[Adapters]] (concept) — `sync` and `watch` walk configured adapters to ingest sessions; `configure-sources` enables them.
  - fact: `sync` by default loads every ingest-ready coding-agent source with a present store and no `enabled: false`.
- [[Wiki Synthesis]] (concept) — the `synth` command and its known-names and source-summary phases.
  - fact: A real sources pass makes one known-names preparation call and then one source-summary call per queued session or the equivalent chunked calls per document.
- [[Static Site]] (concept) — `build` compiles `wiki/` into `site/` and writes AI-consumable exports.
  - fact: `build` writes `llms.txt`, `llms-full.txt`, `sitemap.xml`, `rss.xml`, `robots.txt`, `graph.jsonld`, and `ai-readme.md`.
- [[Lint Rules]] (concept) — the `lint` command and its registered rules.
  - fact: `lint` is deterministic (no LLM), and `contradiction_detection` is info severity and never fails a run.
- [[Wikilinks]] (concept) — `[[slug|Title]]` display text and link rewriting by `remove`, `discard`, and migrations.
  - fact: `discard` rewrites `[[link]]`s to the discarded name outside `wiki/archive/` into plain text unless `--redirect` is given.
- [[Obsidian]] (entity) — `--vault` supports Obsidian vault overlay mode.
  - fact: `sync --vault` writes new pages inside the given Obsidian or Logseq vault instead of `wiki/`.
- [[Claude Code]] (entity) — a backend for `synth` and automation, and the client that sets `CLAUDE_PROJECT_DIR` for MCP caller attribution.
  - fact: The page states Claude Code sets `CLAUDE_PROJECT_DIR` into every stdio MCP server, giving zero-config caller attribution.
- [[Cursor]] (entity) — a session adapter and synthesis backend (`cursor_cli`), and an MCP client that lacks a zero-config project signal.
  - fact: The page states Cursor currently returns `Method not found` on `roots/list` and injects no workspace env var.
- [[MCP Server]] (entity) — the MCP surface whose six tools are logged to `usage/`.
  - fact: The page lists the six live MCP tools as `wiki_search`, `wiki_read_page`, `wiki_health`, `wiki_sync`, `wiki_export`, and `wiki_add`.
- [[GitHub Pages]] (entity) — not referenced in this page; omitted.
- [[Ollama]] (entity) — one of the synthesis backends named in `synth` and `install-automation`.
  - fact: The page lists `ollama` as a valid `synthesis.backend` value for local synthesis.
- [[Prompt Caching]] (concept) — not described in this page; omitted.
- [[Observability]] (concept) — `sync --status`, `usage`, and `trace` report on sync state, telemetry, and provenance.
  - fact: `trace` walks `sources:` and `source_file:` frontmatter to print the provenance chain from a page to raw transcripts.

## Contradictions

Not checked against existing wiki content.