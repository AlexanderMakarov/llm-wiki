---
title: "llmwiki documentation"
type: source
tags: [wiki-add, raw-doc, index, llmwiki, documentation-hub, session-transcripts, agent-adapters, static-site]
date: 2026-12-22
source_file: raw/docs/index/llmwiki-documentation.md
project: index
model: 
last_updated: 2026-12-22
---
## Summary

This is the navigation hub for the llmwiki documentation, a local, stdlib-only Python tool that builds a searchable, interlinked knowledge base from AI coding-agent session transcripts. The page is a `type: navigation` shell with `docs_shell: true` in its frontmatter, and it links out to tutorials, adapter references, deploy guides, reference pages, and contributor docs. The page itself describes no release status; its "What's new" section defers to the CHANGELOG and states that the version number is substituted at build time.

## Key Claims

- llmwiki runs in two interchangeable modes: API mode (Python with the Anthropic API, requires `ANTHROPIC_API_KEY`, per-token cost, batch and parallel concurrency) and Agent mode (uses the user's running Claude Code or Codex CLI, no API key, cost included in the agent subscription, serial concurrency).
- The page describes llmwiki as having no database, account, or cloud requirement, and as having only `markdown` as its third-party runtime dependency.
- The MCP server reference lists six stdio tools: `wiki_search`, `wiki_read_page`, `wiki_health`, `wiki_sync`, `wiki_export`, and `wiki_add`.
- The "What llmwiki is not" section states it is not a vector database, not a RAG framework, and not a hosted service.
- The "Getting started" tutorials are listed as 5 minutes each, and the page says that if setup is not working within 10 minutes, the problem should be reported as a docs bug.
- The version shown in "What's new" is substituted from `llmwiki/__init__.py:__version__` at build time, so the hub does not need manual edits per release.

## Key Quotes

> "A local, stdlib-only Python knowledge base built from your AI-coding-agent session transcripts." — the page's opening description of the tool.

> "The only third-party runtime dependency is `markdown`." — the stated dependency footprint, in the "What llmwiki is not" section.

> "The version above is substituted from `llmwiki/__init__.py:__version__` at build time, so this hub stays current on every release without a manual edit (#457)." — the page's note on how its version line stays current.

## Connections

- [[llmwiki]] (entity) — the tool these docs describe; the hub indexes its tutorials, adapters, deploy guides, and reference pages.
  - fact: The page describes llmwiki as a local, stdlib-only Python knowledge base built from AI-coding-agent session transcripts.
- [[Claude Code]] (entity) — one of the agents the docs cover, with its own tutorial and adapter reference, and one of the two agents used in Agent mode.
  - fact: Agent mode uses the user's running Claude Code or Codex CLI rather than an API key.
- [[Codex CLI]] (entity) — second agent covered in Agent mode, with its own tutorial that covers syncing from `~/.codex/sessions/`.
  - fact: The Codex CLI tutorial covers syncing from `~/.codex/sessions/` and live-session filtering.
- [[Adapters]] (concept) — the hub links adapter references for ten sources, including Cursor, Gemini CLI, Copilot, Obsidian, OpenCode, OpenClaw, and ChatGPT.
- [[MCP Server]] (entity) — the MCP server reference page lists six stdio tools.
  - fact: The MCP reference lists six stdio tools: `wiki_search`, `wiki_read_page`, `wiki_health`, `wiki_sync`, `wiki_export`, and `wiki_add`.
- [[Wiki Synthesis]] (concept) — the synthesis cost and prompt caching reference pages cover how LLM synthesis is priced and cached.
- [[Prompt Caching]] (concept) — the hub links a prompt caching and batch API reference page.
- [[Static Site]] (concept) — the deploy section links guides for publishing the compiled site to GitHub Pages, GitLab Pages, Docker/GHCR, Vercel/Netlify, and PyPI.
- [[GitHub Pages]] (entity) — one of the listed deploy targets, with its own guide.
- [[Obsidian]] (entity) — has an adapter reference and a tutorial for bringing an existing Obsidian or Logseq vault into llmwiki.
- [[Wikilinks]] (concept) — the wiki's cross-referencing format, which the documentation's "Knowledge Graph" and `/wiki-graph` workflows operate on.
- [[Lint Rules]] (concept) — the `/wiki-lint` command is listed in the local-use section.
- [[Cursor]] (entity) — has both a Cursor Agent CLI adapter and a Cursor IDE adapter reference.
- [[Gemini CLI]] (entity) — has an adapter reference page.
- [[GitHub Copilot]] (entity) — has a Copilot adapter reference page.

## Contradictions

Not checked against existing wiki content.