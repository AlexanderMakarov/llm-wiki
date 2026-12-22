---
title: "Slash commands reference"
type: source
tags: [wiki-add, raw-doc, reference-slash-commands, llmwiki-slash-commands, wiki-pipeline, agent-kit, claude-code-commands, vault-cli]
date: 2026-12-22
source_file: raw/docs/reference-slash-commands/slash-commands-reference.md
project: reference-slash-commands
model: 
last_updated: 2026-12-22
---
## Summary

This navigation reference documents the twelve `/wiki-*` slash commands that `llmwiki install-agent-kit` installs for use inside Claude Code, plus the four agent-kit skills that run the same work automatically. Each entry covers what the command does, the CLI it wraps (or that it is model-orchestrated), and example invocations. The page also gives a CLI-vs-slash decision guide, the lint rule list, and steps for adding a new command. The document does not state a draft or unofficial status; it describes itself as the reference for the shipped command set.

## Key Claims

- The agent kit installs twelve vault-pipeline commands; maintainer and AWOS delivery commands (`/release`, `/fix-bug`, `/implement-feature`) are not installed by the agent kit.
- `/wiki-init` scaffolds `raw/`, `wiki/`, and `site/`, seeds `wiki/index.md`, `wiki/log.md`, `wiki/overview.md`, and six navigation files.
- `/wiki-sync` wraps `llmwiki sync`; when `--since` is omitted, the durable lookback in config (`filters.since` / `adapters.*.since`) applies on bare `/wiki-sync`.
- `/wiki-ingest` is a model-orchestrated workflow with no single CLI wrapper; trusted hubs still require review and ingest is not an auto-promote path.
- `/wiki-synth` runs two LLM jobs per run (known-names prepare plus one ask per queued file); harvest is offline. Ctrl+C harvests from written pages and exits 130. The document says a separate consolidate-topics step should not be run.
- `/wiki-candidates` triages candidate stubs and possible duplicate live pages; the document says promote fills an empty `## Key Facts` offline, while `rewrite-key-facts` is opt-in and needs an LLM.
- `/wiki-lint` runs every registered deterministic lint rule, and the document lists twenty-two rules in order.
- `/wiki-all` runs sync, synth, build, graph, and lint; the document says `--no-synth` is the option that keeps the run away from the AI provider.
- The four skills are `llmwiki-sync`, `llmwiki-ingest`, `llmwiki-query`, and `llmwiki-all`; they are invoked by the model based on matching descriptions.
- Lint is for detecting problems; the document says `--fail-on-errors` exits non-zero only on errors.

## Key Quotes

> "Every `/wiki-*` command `llmwiki install-agent-kit` ships — what it does, what it runs under the hood, and a realistic invocation example." — the page's scope statement.

> "**Rule of thumb:** if the output is for *you* to read + act on manually, use the CLI. If the output should feed back into an LLM turn, use the slash" — the guidance for choosing between CLI and slash.

> "Do not run a separate consolidate-topics step — known-names prepare is part of `synth`." — stated under `/wiki-synth`.

## Connections

- [[llmwiki]] (entity) — the project whose CLI and agent kit these commands wrap
  - fact: The commands wrap `python3 -m llmwiki` subcommands such as `init`, `sync`, `synth`, `lint`, `build`, and `all`.
- [[Claude Code]] (entity) — the agent where these slash commands are used
  - fact: The page says the commands are used inside Claude Code and land there via `llmwiki install-agent-kit --dest PATH`.
- [[Codex CLI]] (entity) — another agent the page names as a host for these commands
  - fact: The page's `/wiki-sync` description mentions converting Codex sessions, and it says the slash commands are used inside Claude Code or Codex.
- [[Adapters]] (concept) — the ingest sources that `/wiki-sync` converts
  - fact: `/wiki-sync` converts sessions from Claude Code, Codex, Cursor, and other agents into `raw/sessions/`.
- [[Wiki Synthesis]] (concept) — the step `/wiki-synth` performs
  - fact: `/wiki-synth` synthesizes pending raw into `wiki/sources/` and then harvests candidates.
- [[Lint Rules]] (concept) — the registered rules `/wiki-lint` runs
  - fact: `/wiki-lint` runs twenty-two registered rules, and the document says they are all deterministic with no LLM.
- [[Static Site]] (concept) — output of `/wiki-build` and `/wiki-all`
  - fact: `/wiki-build` regenerates the static HTML site; `/wiki-graph` output is auto-copied to `site/graph.html` during build.
- [[Knowledge Graph]] (concept) — built by `/wiki-graph`
  - fact: `/wiki-graph` builds the graph with nodes as wiki pages and edges as `[[wikilinks]]`, emitting `graph/graph.json` and `graph/graph.html`.
- [[Wikilinks]] (concept) — the link syntax the graph and queries use
- [[Frontmatter]] (concept) — checked by lint rules
  - fact: The lint rules `frontmatter_completeness` and `frontmatter_validity` check frontmatter.
- [[Ollama]] (entity) — not named in this document; omit.

## Contradictions

Not checked against existing wiki content.