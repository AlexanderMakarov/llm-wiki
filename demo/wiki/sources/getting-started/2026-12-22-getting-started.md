---
title: "Getting started"
type: source
tags: [wiki-add, raw-doc, getting-started, llmwiki-install, session-sync, shell-completion, obsidian-vault]
date: 2026-12-22
source_file: raw/docs/getting-started/getting-started.md
project: getting-started
model: 
last_updated: 2026-12-22
---
## Summary

This is the "Getting started" quickstart for llmwiki, a tool that builds a browsable wiki from coding-agent sessions. It covers prerequisites, cloning and installing the code, creating a separate vault for personal data, the core `sync`/`synth`/`build` commands, adding non-session documents, scheduling automation, and optional Claude Code hooks. The document is tagged as a raw doc added via `wiki-add` and does not state any draft or unofficial status.

## Key Claims

- Prerequisites are Python ≥ 3.12 and `git`, plus existing session stores from at least one supported agent.
- A bare `llmwiki sync` runs every enabled coding-agent source whose store exists on disk; `--adapter <name>` limits a run to one source.
- The git clone holds code and demo seeds only; transcripts, wiki pages, and the built site live in a vault directory outside the repo.
- Setup scripts install the `markdown` runtime dependency and do not scaffold `raw/`, `wiki/`, or `site/` inside the clone.
- With `vault.default_path` set in a gitignored `config.json`, `sync`, `build`, `synth`, `queue`, `lint`, and `init` target the vault without a `--vault` flag.
- Shell completion for command names is offered by `setup.sh` on macOS/Linux when run interactively, and is skipped when `LLMWIKI_SKIP_COMPLETION=1` is set or setup runs non-interactively.
- `llmwiki add` writes raw docs to `<vault>/raw/docs/` and rebuilds the site by default, and does not synthesize `wiki/sources/` unless `--synthesize` is passed.
- `llmwiki install-automation` asks whether the daily job should only collect sessions or also summarise them; the document notes that summarising contacts an AI provider, while collecting does not.
- The Claude Code `SessionStart` hook backgrounds the sync so it does not block Claude Code startup.

## Key Quotes

> "By the end you'll have a browsable wiki of every coding-agent session you've ever run." — the stated goal of the quickstart.

> "The vault lives outside the repo, so it is never committed and never sent anywhere." — the document's stated privacy property for the vault.

> "Collecting only never contacts an AI provider; summarising does, which is why the wizard points you at `llmwiki synth --estimate` first." — the document's distinction for the automation choice.

## Connections

- [[llmwiki]] (entity) — the tool this quickstart installs and configures
  - fact: The quickstart says `llmwiki init` scaffolds `raw/`, `wiki/`, and `site/` into the vault.
- [[Adapters]] (concept) — session sources are enabled and configured per adapter
  - fact: Sources are configured in `config.json` under `adapters.<name>` or via `llmwiki configure-sources`.
- [[Wiki Synthesis]] (concept) — the `synth` step fills wiki source pages from raw material
  - fact: `llmwiki synth` fills `wiki/sources/` and harvests `wiki/candidates/`, and `add` does not synthesize unless `--synthesize` is passed.
- [[Static Site]] (concept) — `build` compiles the vault into a browsable HTML site
  - fact: `llmwiki build` compiles `<vault>/raw/` and `<vault>/wiki/` into `<vault>/site/`.
- [[Claude Code]] (entity) — the agent whose session store and SessionStart hook are described
  - fact: The optional SessionStart hook is added to `~/.claude/settings.json` to run sync on Claude Code startup.
- [[Obsidian]] (entity) — the document links to an Obsidian adapter page for using a vault as an extra source
- [[Codex CLI]] (entity) — listed among supported agents whose sessions can be synced

## Contradictions

Not checked against existing wiki content.