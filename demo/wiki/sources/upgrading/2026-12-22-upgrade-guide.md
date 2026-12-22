---
title: "Upgrade guide"
type: source
tags: [wiki-add, raw-doc, upgrading, llmwiki-upgrade, schema-migration, breaking-changes, cli-migration, release-notes]
date: 2026-12-22
source_file: raw/docs/upgrading/upgrade-guide.md
project: upgrading
model: 
last_updated: 2026-12-22
---
## Summary

This is the upgrade guide for the `llmwiki` tool (published on PyPI as `llm-wiki-plus`), covering behaviour changes, optional offline migrations, and config or schedule changes between releases from v1.0.0 through 2.5.0. It states that most releases are drop-in and that the guide focuses on what might break, with the full per-release detail deferred to the project CHANGELOG. The document is a navigation page marked as a docs shell.

## Key Claims

- Most `llmwiki` releases are drop-in upgrades; the guide documents only exceptions such as schema migrations, config changes, and behaviour flips affecting the next `sync`.
- Release 2.5.0 stores native-script letters in newly minted path segments, and states that no bulk migration of existing digit-only folders is required.
- Release 2.5.0 changes `llmwiki candidates list --json` from a top-level array to an object with `candidates` and `duplicate_pairs` keys; automation iterating the old array must use `payload["candidates"]`.
- Release 2.5.0 prefers the vault file `usage/session-tokens.json` for Analytics Tokens; steady-state `sync` does not backfill older unchanged sessions, so `migrate session-tokens` is run once after upgrade.
- Release 2.5.0 stores whole documents in one raw file; `add` rejects converted documents over 512 KiB, and `synth` splits long documents in memory into one stitched source page, failing the whole document if any piece fails.
- Release 2.5.0 applies the automation schedule per vault: legacy `llmwiki-maintain` schedules keep running until the next `install-automation` for that vault, and `llmwiki doctor` should be run once after upgrading.
- Release 2.4.0 stops `add` and `wiki_add` from synthesizing by default; `--synthesize` or `synthesize: true` opts in.
- Release 2.4.0 makes `synth` and `all` exit with code `75` when the backend reports an exhausted usage quota; the guide says to treat `75` as "retry after the reset time", not as a failure, while a plain `429` stays a per-source error.
- Release 2.4.0 sets `redaction.redact_username` to `false` by default, so new syncs keep real home paths; repositories that commit `raw/` through the Action or reusable workflow must set it to `true`.
- Release 2.2.0 publishes the package as `llm-wiki-plus` on PyPI; the import and CLI name remain `llmwiki`.
- Release 2.1.0 renames several commands (for example `synthesize` to `synth`, `migrate-state` to `migrate state`) and reduces the MCP server to six tools.
- Release 2.0.0 is a breaking release: `llmwiki serve` is removed, `wiki_entity_search` is removed, `consolidate-topics` is removed, and `llmwiki all` now runs sync, synth, build, graph, and lint by default.
- Release 1.4.0 requires Python 3.12 or later and moves vault state into `<vault>/llmwiki-state.json`, requiring a one-time `migrate state` for legacy dotfiles.
- Release 1.5.0 guards downgrades: `sync` refuses to run when the vault's state file was written by a newer `schema_version`, unless `--force-resync` is passed, which reconverts from scratch.
- Release 1.3.0 and 1.2.0 are stated to have no breaking changes and no schema migrations (1.2.0 removes several CLI subcommands and adapters).

## Key Quotes

> "Most releases are drop-in (`pip install -U llm-wiki-plus` or `brew upgrade llmwiki`) — this page documents the exceptions" — the guide's scope statement, establishing that unlisted releases need no action.

> "A failure mid-document fails the whole document (no complete-looking partial page)." — states the 2.5.0 whole-document synth rule, which avoids a silently truncated source page.

> "Exit code `75`… Treat `75` as \"retry after the reset time\", not as a failure." — the 2.4.0 exit-code contract for scripts and schedulers.

> "Schedule repairs are dangerous-tier: they run only after you confirm on a terminal, never with `--yes` alone." — the 2.5.0 doctor rule for automation changes.

## Connections

- [[llmwiki]] (entity) — the CLI tool this upgrade guide describes, distributed on PyPI as `llm-wiki-plus`.
  - fact: The published distribution is `llm-wiki-plus`; the import and CLI remain `llmwiki`.
- [[Wiki Synthesis]] (concept) — the release notes cover `synth` behaviour changes, including exit codes, long-document splitting, and the synthesis prompt for documents.
  - fact: Documents under `raw/docs/` synthesize with `document_page.md`, while a custom `source_page.md` applies to sessions only.
- [[Adapters]] (concept) — several releases change which sources are ingested and how they are filtered or enabled.
  - fact: Obsidian and ChatGPT export stay opt-in (`adapters.*.enabled: true`) in release 2.0.0.
- [[Claude Code]] (entity) — the guide covers pinning the Claude CLI path and Claude session token capture.
  - fact: Release 2.5.0 says re-running `install-automation` pins `synthesis.claude.path` to an absolute path when `synthesis.backend: claude` is used.
- [[Codex CLI]] (entity) — release 2.5.0 covers Codex session token capture.
  - fact: Codex sessions with native `token_count` usage contribute to Analytics Tokens after the 2.5.0 change.
- [[Cursor]] (entity) — the guide covers Cursor Agent CLI, Cursor IDE Composer ingest, and Cursor token hooks.
  - fact: Release 2.4.0 lists `cursor_cli` as a `synthesis.backend` option that shells out to Cursor Agent CLI.
- [[Wikilinks]] (concept) — release 2.4.0 changes the findability and display of wikilinks.
  - fact: The `wikilink-titles` migration rewrites bare `[[slug]]` links to `[[slug|Title]]` for display text.
- [[Lint Rules]] (concept) — several releases add, remove, or change lint rules.
  - fact: Release 2.4.0 removes the R2 raw-anchor check from `page_findability`.
- [[Static Site]] (concept) — most migrations require a rebuild before the site reflects the change.
  - fact: Release 2.5.0 notes the automation problems banner arrives with the next `build`.
- [[Frontmatter]] (concept) — several migrations rewrite frontmatter such as `source_file`, `tags`, and `token_totals`.
  - fact: Release 2.5.0 synth writes `source_file: raw/docs/<path>` and tags such pages `raw-doc` instead of `session-transcript`.
- [[Observability]] (concept) — the 2.5.0 automation changes add a problems banner and missed-run detection to Home.
  - fact: The Home banner lists failed or partly failed Sync, Synth, and Build runs, and missed scheduled runs.
- [[GitHub Actions]] (entity) — the guide warns that the composite Action and reusable workflow can commit real home paths.
  - fact: Repositories that commit `raw/` through the Action must set `redaction.redact_username: true`.
- [[MCP Server]] (entity) — release 2.1.0 reduces the stdio MCP server to six tools and retires several names.
  - fact: The MCP server registers six tools: `wiki_search`, `wiki_read_page`, `wiki_health`, `wiki_sync`, `wiki_export`, `wiki_add`.
- [[Ollama]] (entity) — the guide mentions Ollama as a synthesis backend option with auto-sized context.
  - fact: Ollama is auto-sized from the model and otherwise assumes an 8,192-token context window in release 2.5.0.

## Contradictions

Not checked against existing wiki content.