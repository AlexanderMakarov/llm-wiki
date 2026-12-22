---
title: "Upgrade guide"
type: source
tags: [wiki-add, raw-doc, upgrading, llmwiki-upgrade, schema-migration, breaking-changes, cli-migrations, release-notes]
date: 2026-12-22
source_file: raw/docs/upgrading/upgrade-guide.md
project: upgrading
model: 
last_updated: 2026-12-22
---
## Summary

This is the upgrade guide for the `llmwiki` project, covering how to move between releases from v1.0.0 through the unreleased changes. It is not a drop-in note for every release: it lists schema migrations, config changes, and behaviour flips that affect what happens on the next `sync`, along with the offline `llmwiki migrate` commands and rebuild steps each one requires. The guide states that the canonical per-release detail lives in CHANGELOG.md.

## Key Claims

- Most releases are drop-in upgrades via `pip install -U llm-wiki-plus` or `brew upgrade llmwiki`; the guide documents only the exceptions.
- Since v1.4.0, the state file is `<vault>/llmwiki-state.json`, and `sync` refuses to run when the vault state was written by a newer `schema_version` (the guide says to upgrade the engine rather than downgrade).
- Under #365, `llmwiki candidates list --json` returns an object with `candidates` and `duplicate_pairs` keys instead of a top-level array; `migrate dismissal-ledger` preserves existing keep-distinct rows.
- Under #325, Analytics Tokens prefer `usage/session-tokens.json`; steady-state `sync` only updates new or fingerprint-changed sessions and does not backfill older unchanged ones, so `migrate session-tokens` is run once after upgrade.
- Under #311, `llmwiki add` writes one whole Markdown file under `raw/docs/`; a converted document over 512 KiB is rejected at `add`, and `synth` refuses a legacy raw doc over that limit.
- Under #273, `add` and MCP `wiki_add` no longer synthesize by default; `--synthesize` or `synthesize: true` opts in.
- Under #181, `synth` and `all` exit `75` when the backend reports an exhausted usage quota, which the guide says to treat as "retry after the reset time", not as a failure.
- Under #359, schedules are pinned per vault as `llmwiki-maintain-<slug>-<hash>`; a legacy `llmwiki-maintain` schedule is replaced on the next `install-automation` for its vault.
- Under #253, `redaction.redact_username` defaults to `false`; repositories that commit `raw/` via the composite Action or reusable workflow are told to set it to `true`.
- Under #282, `migrate discarded-topic-links` cleans up links into `wiki/archive/` left by discards before 2.4.0; it may exit 1 and suggest `--redirect` lines for merged candidates.
- Under #307, `migrate doc-source-provenance` fills blank `source_file` claims and swaps `session-transcript` for `raw-doc` on older document pages, and should run before `migrate source-page-paths`.
- Under #374, the state store keeps unrecognized top-level sections from this release on; processes running older code will drop the banner's `outcomes` entries on their next write, so long-running processes should be restarted.

## Key Quotes

> "Update any automation that did `for row in json.load(...)` to iterate `payload["candidates"]`." — the #365 change breaks scripts that assumed a top-level array.

> "`sync` refuses to run when the vault's `llmwiki-state.json` was written by a newer `meta.schema_version`, or is present but unreadable" — the downgrade guard (#29).

> "A plain rate-limit `429` (\"Too Many Requests\") is still a per-source error." — clarifies that only quota exhaustion triggers exit `75`.

## Connections

- [[llmwiki]] (entity) — the project whose release-by-release upgrade steps this guide documents.
  - fact: The guide covers migrations, config changes, and behaviour flips between llmwiki releases from v1.0.0 through unreleased changes.
- [[Adapters]] (concept) — the guide covers adapter-specific changes such as Cursor CLI and Codex capture, and the `cursor_ide` rename.
- [[Wiki Synthesis]] (concept) — synth behaviour changes, including whole-document storage, exit codes, and the document synthesis prompt.
- [[Static Site]] (concept) — the guide repeatedly requires `llmwiki build` after migrations to refresh `site/` HTML and sidecars.
- [[Lint Rules]] (concept) — changes such as the removal of R2 from `page_findability` and the `link_integrity` reports after discards.
- [[Claude Code]] (entity) — the guide notes that a pinned versioned Claude binary can break when Claude Code self-updates.
- [[Codex CLI]] (entity) — Codex sessions with native `token_count` usage now contribute to Analytics Tokens.
  - fact: Re-running `migrate session-tokens` with `--adapter codex_cli --skip-raw` is recommended for a fast Codex-only pass.
- [[Cursor]] (entity) — Cursor Agent CLI and IDE token capture, the managed `stop` hook, and the `cursor_usage_api` opt-in are described.
- [[Frontmatter]] (concept) — migrations rewrite `source_file`, `sources:`, `tags`, and `title` fields on wiki pages.
- [[Wikilinks]] (concept) — `migrate wikilink-titles` rewrites bare `[[slug]]` to `[[slug|Title]]`; `migrate discarded-topic-links` rewrites links into the archive.
- [[Observability]] (concept) — the guide describes the problems banner and missed-run detection added under #374.
- [[Prompt Caching]] (concept) — mentioned only through the Ollama prompt-caching reference, not described in detail here.

## Contradictions

Not checked against existing wiki content.
