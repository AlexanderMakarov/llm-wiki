---
title: "Competitor Landscape"
type: source
tags: [wiki-add, raw-doc, competitor-landscape, agent-memory-tools, competitor-comparison, mcp-memory, llmwiki-positioning, karpathy-llm-wiki]
date: 2026-12-22
source_file: raw/docs/competitor-landscape/competitor-landscape.md
project: competitor-landscape
model: 
last_updated: 2026-12-22
---
## Summary

The document is a "Competitor Landscape" page describing how llmwiki compares with other tools that persist memory across agentic coding tools. It contains a function-comparison grid (llmwiki, agentmemory, mem0, TencentDB Agent Memory), a note on similarly named or similar-shaped projects, llmwiki's stated positioning, and a list of cases where llmwiki is not the right tool. It is tagged as a raw doc added via `wiki-add`; the text does not state a draft or approval status.

## Key Claims

- Every AI coding agent writes full session transcripts to disk, and the document says the next agent cannot see those sessions without a memory tool.
- llmwiki exposes memory to agents through MCP, where the agent calls a tool and nothing is written into the prompt; its static site is for human observation, not the memory itself.
- llmwiki's MCP adds 6 tool descriptions to context, and a page is added only when the agent reads it.
- llmwiki's `synth` step uses an LLM; search, sync, and reading raw pages use no LLM.
- The document lists eleven agents supported by llmwiki across core and contrib adapters, and says PDFs are added with `llmwiki add` rather than synced as an agent.
- llmwiki is described as local-first, with no API keys or accounts, and as having no numpy, torch, node, or database, with `markdown` as its single runtime dependency on Python 3.12+.
- The document says the `watch` process and OS scheduler pull transcripts in, and none push a summary out; agent hooks are described as brittle and not the default.
- The document names three other projects with similar-looking names or shapes that it says do not take coding-agent session stores.
- The document recommends other tools when the user wants recall pushed into the next session without a vault (agentmemory), a memory API for an application (mem0), a shared team memory proxy (TencentDB Agent Memory), or collaborative editing (Notion, Obsidian Publish, or Confluence).

## Key Quotes

> "Every AI coding agent (Claude Code, Codex CLI, Cursor, Copilot, Gemini CLI and others) writes a full session transcript to disk." — the problem statement that motivates the comparison.

> "Nothing is written into the prompt." — llmwiki's stated output mechanism for agents, which distinguishes it from the hook-based recall of agentmemory and TencentDB Agent Memory.

> "You have only a few sessions: writing notes by hand is enough" — one of the cases the document lists as not needing llmwiki.

## Connections

- [[llmwiki]] (entity) — the project the page positions and compares against other memory tools
  - fact: The document describes llmwiki as local-first, with no cloud, API keys, or accounts, and as using a single runtime dependency (`markdown`) on Python 3.12+.
  - fact: The document says llmwiki's `build` writes a static site so a person can see pipeline state, token and cache metrics, and health.
- [[MCP Server]] (entity) — the mechanism llmwiki uses to expose the vault to agents
  - fact: The document states that llmwiki's agents use MCP against the vault, and that agents do not need the static site.
- [[Adapters]] (concept) — the source adapters that connect agents to the vault
  - fact: The document says llmwiki supports eleven agents across core and contrib adapters, with a clean adapter interface for adding more.
- [[Wiki Synthesis]] (concept) — the `synth` step that derives entities and concepts
  - fact: The document says an LLM is used for `synth`, and that it derives entities and concepts from raw data that stays searchable.
- [[Static Site]] (concept) — llmwiki's human-facing output
  - fact: The document says the static site is how a person observes the vault and is not the memory itself.
- [[Claude Code]] (entity) — one of the agents listed as writing session transcripts and supported by llmwiki
- [[Codex CLI]] (entity) — one of the agents listed as writing session transcripts and supported by llmwiki
- [[Cursor]] (entity) — one of the agents listed as writing session transcripts and supported by llmwiki
- [[GitHub Copilot]] (entity) — one of the agents listed as writing session transcripts; the document also lists Copilot Chat and Copilot CLI as supported by llmwiki
- [[Gemini CLI]] (entity) — one of the agents listed as writing session transcripts and supported by llmwiki
- [[Obsidian]] (entity) — listed among llmwiki's supported agents; the document also compares the Karpathy LLM Wiki plugin for Obsidian
- [[Knowledge Graph]] (concept) — the document says llmwiki's knowledge base layers are sources, entities, concepts, projects, and syntheses, interlinked with wikilinks
  - fact: The document says the Karpathy-standard layers are sources, entities, concepts, projects, and syntheses, all interlinked with wikilinks.
- [[Wikilinks]] (concept) — the cross-reference links the document says interlink llmwiki's pages
  - fact: The document states that llmwiki's pages are all interlinked with wikilinks.

## Contradictions

Not checked against existing wiki content.