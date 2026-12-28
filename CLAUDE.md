# llmwiki — Claude Code Schema

This file is for **people changing llmwiki itself**. It is the vault schema the product implements (per [Karpathy's spec](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)), kept here so contributors and tests agree with what a user's wiki looks like.

If you *use* llmwiki on your own sessions, do not work inside this repository. Install the package and the agent kit, then run `/wiki-sync` from your own project:

```bash
pip install llm-wiki-plus
llmwiki install-agent-kit --dest ~/.claude
```

> **Changing llmwiki's own code or docs?** Read [`CONTRIBUTING.md`](CONTRIBUTING.md), whose short form is loaded automatically from [`.claude/rules/contributing.md`](.claude/rules/contributing.md) when you touch `llmwiki/`, `tests/`, `scripts/`, or `docs/`. Run `ruff check` and `python3 -m pytest tests/ -q` before pushing. CI greps every committed `*.md` and `*.py` for strings that must never reach the repo (real usernames, personal paths): read [`.github/workflows/ci.yml`](.github/workflows/ci.yml) for the enforced list rather than guessing at it, and write about one with a placeholder — naming it literally, even to document it, trips the gate.
>
> **Tests assert product behaviour, not the edit.** Cover CLI/HTML/contracts the user (or operator) can observe. Do not add pytest that only proves a refactor happened — e.g. which `tests/*.py` files exist, were renamed, or match a hard-coded filename list. Layout and naming conventions live in [`docs/CODING_STANDARDS.md`](docs/CODING_STANDARDS.md); review and docs enforce them.

## Three layers

```
raw/           IMMUTABLE. Session transcripts converted from ~/.claude/projects/*/*.jsonl.
               Flat naming: YYYY-MM-DDTHH-MM-project-slug.md (no subdirectories).
               Never modify files here. Treat as source-of-truth for facts.

wiki/          YOU OWN THIS. LLM-generated pages that summarise, cross-reference, and
               synthesise the raw layer. All of your writes go here.
  index.md         Catalog of every page in the wiki. Update on every ingest.
  log.md           Append-only chronological record of every operation.
  overview.md      Living synthesis across all sources.
  sources/         One summary page per raw source (kebab-case slug).
  candidates/      Pending entity/concept stubs from harvest — review before promote (#90).
  entities/        People, companies, products (TitleCase.md).
  concepts/        Ideas, frameworks, methods, theories (TitleCase.md).
  projects/        Codebases and work streams, seeded from session metadata (kebab-case slug).
  syntheses/       Saved query answers (kebab-case slug). Written by an agent or a
                   person answering a question — no pipeline step generates one.
  archive/         Cold storage: candidates a reviewer dismissed as noise, and pages
                   `llmwiki remove` archives after their last source is removed, kept for
                   history. Not a live page set — never catalogued in index.md, linted,
                   a graph node, tagged, or searchable/quotable via MCP. Discard turns
                   every [[wikilink]] to the name into plain text (or, with --redirect,
                   points it at an existing page that records the name under
                   ## Aliases), so no link points into archive/; a link that still
                   does reads as broken. The candidate harvest and the synth topic
                   vocabulary treat archived names as settled, so a dismissal sticks
                   instead of being re-proposed every synth. [v0.2+]

site/          GENERATED. Static HTML from `python3 -m llmwiki build`. Do not edit by hand.
```

Canonical loop: `sync / add → synth (sources + harvest) → review candidates → build`. `synth` does not rebuild `site/` — run `build` after harvest (or review) when you want Home/Analytics counts refreshed.

## Slash commands (and what they do)

| Command | Intent | Workflow |
|---|---|---|
| `/wiki-sync` | Convert new `.jsonl` sessions into `raw/sessions/` AND ingest them into `wiki/` | Runs `python3 -m llmwiki sync`, then executes the Ingest Workflow below for each new file |
| `/wiki-ingest <path>` | Ingest one source or folder | Executes the Ingest Workflow for the given path |
| `/wiki-synth` | Synthesize pending raw → `wiki/sources/`, then harvest candidates | Runs `python3 -m llmwiki synth` |
| `/wiki-candidates` | Review pending stubs under `wiki/candidates/` | Promote / flip+promote / merge / discard / `apply --actions`; site `/candidates.html` |
| `/wiki-query <question>` | Answer a question from the wiki | Executes the Query Workflow below |
| `/wiki-lint` | Find orphans, broken links, stale pages | Executes the Lint Workflow below |
| `/wiki-build` | Regenerate the static HTML site | Runs `python3 -m llmwiki build` |
| `/wiki-update` | Update one wiki page in place (v0.2+) | Surgical edit of one page without re-ingest |
| `/wiki-graph` | Build the knowledge graph (v0.2+) | Walks `[[wikilinks]]` → `graph/graph.json` + `graph.html` |
| `/wiki-reflect` | Higher-order self-reflection over the wiki (v0.2+) | Finds gaps, patterns, and suggests new pages |

## Ingest Workflow

Triggered by `/wiki-ingest <path>` or `/wiki-sync`.

1. **Read the source file(s)** under `raw/` using the Read tool.
2. **Read wiki context** — `wiki/index.md` and `wiki/overview.md` — so you know what's already there.
3. **For each source file**, write `wiki/sources/<slug>.md` using the Source Page Format below. `<slug>` comes from the YAML frontmatter's `slug` field when present, otherwise from the filename.
4. **Update `wiki/index.md`** — add the new source under `## Sources`.
5. **Update `wiki/overview.md`** — revise the synthesis if the new source adds substantial new information. Don't rewrite for trivia.
6. **Create/update entity pages** (`wiki/entities/<Name>.md`) for any people, companies, products, tools, libraries mentioned. TitleCase filename.
7. **Create/update concept pages** (`wiki/concepts/<Name>.md`) for any ideas, patterns, frameworks, or decisions mentioned.
8. **Create/update project pages** (`wiki/projects/<slug>.md`, `type: project`) for any codebase or work stream mentioned. Kebab-case filename matching the session `project` slug. A project is never an entity page.
9. **Cross-link** everything with `[[wikilinks]]` under `## Connections` on every page.
10. **Flag contradictions** — every source page has a `## Contradictions` section. If a new source contradicts existing wiki content, write one bullet per conflicting page there (and on the affected page), quoting each side: `- Contradicts [[OtherPage]]: this source says "…"; [[OtherPage]] says "…".` Do not silently overwrite. Otherwise write exactly `Not checked against existing wiki content.`
11. **Append to `wiki/log.md`** with the format: `## [YYYY-MM-DD] ingest | <title>`

### Session-derived source specifics

Files under `raw/sessions/<YYYY-MM-DDTHH-MM>-<project>-<slug>.md` are auto-generated from `.jsonl` transcripts (flat naming, no subdirectories). They have rich YAML frontmatter (`project`, `slug`, `started`, `model`, `tools_used`, `gitBranch`, etc.). When ingesting these:

- **Trust the frontmatter** — don't re-infer metadata from the body
- **Do NOT copy the Conversation section verbatim** — treat it as raw material to summarize
- **Create or update the project page** at `wiki/projects/<project-slug>.md` (`type: project`, slug taken from the frontmatter `project` field) with a bulleted session list under `## Sessions`
- **Extract decisions** — anything the user explicitly locked ("decision locked", "let's go with", "I decided...") goes into `wiki/concepts/`
- **Extract tools + libraries** — every `tools_used` entry and every library mentioned in code previews becomes a potential entity page
- **If `is_subagent: true`** — link the page as a child of its parent session rather than a standalone page

## Source Page Format

```markdown
---
title: "Source Title"
type: source
tags: [claude-code, session-transcript]
date: YYYY-MM-DD
source_file: raw/sessions/<YYYY-MM-DDTHH-MM>-<project>-<slug>.md
project: <project-slug>
model: <model-id>
---

## Summary
2–4 sentence synthesis of what the session accomplished.

## Key Claims
- Claim 1
- Claim 2
- Claim 3

## Key Quotes
> "Quote here" — context

## Connections
- [[EntityName]] — how they relate
- [[ConceptName]] — how it connects

## Contradictions
- Contradicts [[OtherPage]]: this source says "…"; [[OtherPage]] says "…".
```

With no conflict recorded, `## Contradictions` holds exactly `Not checked against existing wiki content.`

## Entity / Concept / Project Page Format

```markdown
---
title: "Entity Name"
type: entity  # or: concept, project
tags: []
sources: [source-slug-1, source-slug-2]
last_updated: YYYY-MM-DD
---

# Entity Name

## Key Facts
- Fact 1
- Fact 2

## Sessions
- [[session-slug]] (YYYY-MM-DD) — what happened

## Connections
- [[RelatedEntity]]
- [[RelatedConcept]]
```

## Query Workflow

Triggered by `/wiki-query <question>`.

1. Search with the MCP tool `wiki_search`, using one distinctive word, and open the best pages with `wiki_read_page`. Without the MCP tools, read `wiki/index.md` and `wiki/overview.md` to identify relevant pages, and follow steps 2 and 3.
2. **(v0.5, #60) Before descending into a folder, read its `_context.md`** if one exists (e.g. `wiki/entities/_context.md`, `wiki/concepts/_context.md`). The context file is a one- or two-paragraph description of what lives in that folder — use it to decide whether the folder is worth walking into for the current query, and which of its pages to read in full versus skip. This saves context tokens on every deep query.
3. Use Read on the matching pages.
4. Synthesise an answer with inline `[[wikilink]]` citations.
5. If the answer is substantial (3+ paragraphs), ask the user if they want it saved to `wiki/syntheses/<slug>.md`.
6. Append to `wiki/log.md` with `## [YYYY-MM-DD] query | <question>`.

## Lint Workflow

Triggered by `/wiki-lint`.

Use Grep and Read to find:

1. **Orphan pages** — wiki pages with no inbound `[[links]]` from any other page.
2. **Broken wikilinks** — `[[Name]]` pointing to a page that does not exist.
3. **Contradictions** — claims that conflict across pages. `llmwiki lint` (`contradiction_detection`, info only) lists source pages missing the section and sections other than `Not checked against existing wiki content.`
4. **Stale summaries** — pages whose `last_updated` is older than the newest source that contributes to them.
5. **Missing entity pages** — entities mentioned in 3+ source pages but lacking their own page.
6. **Data gaps** — questions the wiki can't answer; suggest new sources or queries.
7. **(v0.5, #60) Uncontexted folders** — any `wiki/` subfolder containing >10 `.md` files that lacks a `_context.md` stub. Large knowledge folders without a context description make deep queries more expensive per call — suggest creating a stub that describes what lives there. Use `python3 -c "from llmwiki.context_md import find_uncontexted_folders; from pathlib import Path; print(list(find_uncontexted_folders(Path('wiki'))))"` or load the helper directly.

Do not hand-repair the catalog. Unlisted pages, dead index links, and stale `(count)` headings are reconciled automatically during `sync`, `synth`, and `remove` (#71) — do not edit `wiki/index.md` bullet by bullet. Run `llmwiki lint --rules index_sync` to verify the catalog matches disk.

Output a report to the chat. Ask the user if they want it saved to `wiki/lint-report.md`.

## Naming Conventions

- **Source slugs**: `kebab-case` (matches the raw filename without `.md`)
- **Entity pages**: `TitleCase.md` (e.g., `OpenAI.md`, `AndrejKarpathy.md`)
- **Concept pages**: `TitleCase.md` (e.g., `ReinforcementLearning.md`, `RAG.md`)
- **Project pages**: `kebab-case.md` (matches the session frontmatter's `project` slug)
- **Synthesis pages**: `kebab-case.md`

## Index Format

Every section heading carries a `(count)` of pages in that section. Update the count when adding/removing a page so the index stays scannable past ~50 pages (#387 U6).

```markdown
# Wiki Index

## Overview (1)
- [Overview](overview.md)

## Sources (N)
- [Source Title](sources/slug.md) — one-line summary

## Entities (N)
- [Entity Name](entities/EntityName.md) — one-line description

## Projects (N)
- [project-slug](projects/project-slug.md) — one-line description

## Concepts (N)
- [Concept Name](concepts/ConceptName.md) — one-line description

## Syntheses (N)
- [Analysis Title](syntheses/slug.md) — what question it answers
```

## Log Format

Each entry starts with `## [YYYY-MM-DD] <operation> | <title>` so it's grep-parseable:

```
grep "^## \[" wiki/log.md | tail -10
```

Operations: `sync`, `ingest`, `query`, `lint`, `build`.

The `Processed:` detail may carry a short producer breakdown instead of a bare count, e.g. `- Processed: 2 Claude · 1 Cursor · 0 docs`, which the Analytics "Recent activity" widget renders verbatim.

## Hard rules

1. **`raw/` is immutable.** Never modify files under `raw/`. If source data is wrong, fix the converter, not the output. **Enforced at runtime as of #326**: `llmwiki sync` refuses to overwrite an existing `raw/` file unless you pass `--force`; failures go into `.llmwiki-quarantine.json` so you can see what didn't sync and why. Non-AI adapters (Obsidian, Jira, Meeting, PDF) are opt-in only — they never fire on a default `sync` without explicit `enabled: true` in `sessions_config.json`.
2. **No silent overwrites.** When ingest conflicts with existing wiki content, write one bullet per conflicting page under `## Contradictions`, quoting each side. The section is always present; with no conflict recorded it holds exactly `Not checked against existing wiki content.` Lint reports it as info only.
3. **Cross-link everything.** Every page should have a `## Connections` section with at least one `[[wikilink]]`.
4. **Frontmatter is authoritative.** Always fill `title`, `type`, `tags`, `sources` (where applicable), and `last_updated`.
5. **One commit per page group** when publishing to git — match the PR rules in the open-source framework.
6. **Always rebuild static site** after relevant to it change implemented.

## Upgrading between versions

After upgrading to a new `llmwiki` release (e.g., via `pip install -U llm-wiki-plus` or `brew upgrade llmwiki`), **read `docs/UPGRADING.md` before running the first `sync` or `build`**. The guide documents schema migrations, config changes, and behaviour flips that might affect your wiki. Per-release detail is in `CHANGELOG.md`.

Most releases are drop-in upgrades. When migrations are needed, the upgrade guide lists them between your old and new version — apply any migrations listed before syncing, or your next run may fail or silently produce incorrect output.

Vault migrations are named subcommands of `llmwiki migrate`, never new top-level CLI commands. When adding one, register it under `migrate` in `llmwiki/cli.py`. List with `llmwiki migrate` or `llmwiki migrate --list`; apply with `llmwiki migrate <name>`.
