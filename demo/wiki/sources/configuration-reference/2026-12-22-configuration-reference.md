---
title: "Configuration Reference"
type: source
tags: [wiki-add, raw-doc, configuration-reference, llmwiki-cli, config-json, llmwiki-json-lint, sync-lookback]
date: 2026-12-22
source_file: raw/docs/configuration-reference/configuration-reference.md
project: configuration-reference
model: 
last_updated: 2026-12-22
---
## Summary

This document is the configuration reference for the llmwiki project. It covers the CLI subcommands and their flags, the `config.json` schema and section defaults, the vault-level `llmwiki.json` lint opt-out file, environment variables, `.llmwikiignore` patterns, and per-adapter settings. It is filed as a raw doc with tags `wiki-add` and `raw-doc`, and its frontmatter gives no approval or draft status.

## Key Claims

- `llmwiki sync` converts agent session transcripts into markdown under `raw/sessions/`; by default per-file errors are quarantined and the run exits 0, unless `--fail-on-errors` is passed.
- `llmwiki build` writes AI-consumable exports (`llms.txt`, `llms-full.txt`, `graph.jsonld`, `sitemap.xml`, `rss.xml`, `robots.txt`, `ai-readme.md`) into the output directory, and the document states there is no separate `export` subcommand.
- `llmwiki lint` skips rules the wiki disabled in `llmwiki.json`, and every report names the skipped rules.
- `--min-refs` defaults to 3; an unresolved link is reported only when the target is named by at least that many distinct `wiki/sources/` pages, except that targets named by zero source pages are always reported.
- Sync lookback precedence, per adapter, is: CLI `--since`, then adapter `YYYY-MM-DD`, then adapter `"all"`, then `filters.since`, then unlimited.
- Sessions skipped only because of lookback are not written to `llmwiki-state.json`, so a later wider window can reconsider them.
- Lookback GC removes state keys for coding-agent adapters with a durable lookback only; it does not delete `raw/`, and notes/export intake (`is_ai_session: false`) is not garbage-collected.
- `llmwiki.json` disables lint rules on/off only. A declaration that cannot be honoured (unknown rule name, invalid JSON, or malformed `disabled_rules`) causes exit 2 rather than a silent skip.
- The document warns that disabling a rule hides any findings it would have produced, and reserves that for checks that cannot apply to a wiki.
- Default synthesis backend is `"dummy"`; `synthesis.claude.lean` defaults to true, and the document states that lean mode is about 9x cheaper per page, measured.

## Key Quotes

> "Rules the wiki switched off in its `llmwiki.json` never run, and every report names them." — explains how lint reports disabled rules.

> "A declaration nobody can read might be switching every check off, so reporting the wiki as clean would be a guess dressed up as a result" — the document's rationale for treating unreadable lint declarations as errors.

> "This is not a noise filter. A disabled rule does not run, so anything it *would* have found is simply absent from the report" — a warning about using `disabled_rules`.

## Connections

- [[llmwiki]] (entity) — the project this configuration reference documents
  - fact: The document describes the `llmwiki` CLI subcommands (`init`, `sync`, `build`, `graph`, `lint`, `all`, `version`) and their flags.
- [[Adapters]] (concept) — per-adapter configuration in `config.json`
  - fact: The document lists adapter config keys such as `claude_code`, `codex_cli`, `cursor_ide`, `obsidian`, and `jira`, each with `roots`, `enabled`, or `since` fields.
- [[Wiki Synthesis]] (concept) — the `synthesis` section of `config.json`
  - fact: The `synthesis.backend` key accepts `"dummy"`, `"ollama"`, `"claude"`, or `"cursor_cli"`, with `"dummy"` as default.
- [[Prompt Caching]] (concept) — not discussed in this document; omitted
- [[Lint Rules]] (concept) — the `lint` subcommand and `llmwiki.json` `lint.disabled_rules`
  - fact: `--min-refs` defaults to 3, and `llmwiki.json` `lint.disabled_rules` accepts either a bare list or an object mapping each rule name to a reason.
- [[Wikilinks]] (concept) — the `link_integrity` check and `--min-refs` threshold
  - fact: Unresolved `[[wikilink]]` targets are reported only when at least `--min-refs` distinct `wiki/sources/` pages name them, unless no source page names them at all.
- [[Ollama]] (entity) — a synthesis backend with its own config keys
  - fact: `synthesis.ollama` defaults to model `llama3.1:8b`, base URL `http://127.0.0.1:11434`, and a 60-second per-request timeout.
- [[Claude Code]] (entity) — a token-capable agent and a `synthesis.claude` backend
  - fact: `synthesis.claude.model` defaults to `"sonnet"` and `synthesis.claude.timeout` defaults to 180 seconds.
- [[Cursor]] (entity) — the `cursor_cli` and `cursor_ide` adapters and the `cursor_usage_api` option
  - fact: `cursor_usage_api` defaults to `off` and can be set to `dashboard` or `admin`.
- [[GitHub Pages]] (entity) — not discussed in this document; omitted

## Contradictions

Not checked against existing wiki content.