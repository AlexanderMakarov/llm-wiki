---
title: "Docs style guide"
type: source
tags: [wiki-add, raw-doc, style-guide, documentation-voice, tutorial-structure, callouts, markdown-linking]
date: 2026-12-22
source_file: raw/docs/style-guide/docs-style-guide.md
project: style-guide
model: 
last_updated: 2026-12-22
---
## Summary

This document is the style guide for anyone adding or editing documentation under `docs/` in the llmwiki project. It sets rules for prose voice, tutorial skeleton and required sections, callout syntax, code-block fencing, internal and external linking, and the tests that guard the docs. The frontmatter tags it as a `wiki-add` and `raw-doc`, and its frontmatter type is `navigation`, but the body itself makes no statement about its approval or official status.

## Key Claims

- Documentation prose should be minimal and authoritative; visual tokens (type, colour, motion) are defined in `maintainers/brand-system.md`, which the guide says to use for site CSS and UI chrome.
- Prose should be concise, evidence-first, free of exclamation marks, free of emoji in body copy, written in second person active voice, and should not narrate the writer's own narration.
- Every file under `docs/tutorials/` follows one skeleton: header, Why, numbered Steps, Verify, Troubleshooting, Next, in that order. The guide says the doc-structure guardrail test enforces this.
- Callouts use blockquotes with three recognised prefixes: **Trusted.**, **Warning.**, and **Result.**; custom callout syntax is not used.
- Shell commands take a `$` prefix only when output follows on the next lines in the same block. Python fences use `python`, not `py`.
- Cross-links within `docs/` are relative paths ending in `.md`; the static-site build rewrites them to `.html`. External links use canonical URLs without tracking params, and links should not target `master` when a tagged version is available.
- A new tutorial takes the next number after the current last tutorial (stated as `07`), is added to `docs/index.md`, and requires running the guardrail test and a local build before it is considered done.
- Reference pages under `docs/reference/` have no required sections or step numbering.
- The guide prohibits a TL;DR, embedded videos, raw HTML or `<script>` in tutorial bodies, and naming a file `README.md` in `docs/`. It states that pushing without running the tests is not allowed.

## Key Quotes

> "Minimalism + trust & authority. That's the whole brand for *prose*." — establishes the voice standard that all later rules build on.

> "Don't name a file `README.md` in `docs/`. GitHub surfaces it over `index.md`, which breaks the hub." — the stated reason for the naming prohibition.

> "If the test fails with a clear message, fix the content. If it fails with an unclear message, fix the test too — it's docs-protecting docs." — the guide's instruction for handling guardrail failures.

## Connections

- [[llmwiki]] (entity) — the project whose `docs/` tree this style guide governs
  - fact: The guide covers documentation under `docs/` and names `python3 -m llmwiki build` as the local build command.
- [[Static Site]] (concept) — the guide describes how `.md` links are rewritten to `.html` for the static-site build
  - fact: The static-site build rewrites relative `.md` links to `.html`, and the guardrail test checks that every relative link resolves.
- [[Lint Rules]] (concept) — the guardrail test checks tutorial structure, index links, and link resolution
  - fact: `tests/test_docs_structure.py` enforces tutorial skeleton, index-link resolution, title/filename matching, and absence of `<script>` or raw HTML in tutorial bodies.
- [[Wikilinks]] (concept) — the guide governs relative `.md` cross-links in `docs/`, which are distinct from `[[wikilink]]` syntax
  - fact: Cross-links within `docs/` use relative paths ending in `.md`, not wikilink syntax.
- [[GitHub Pages]] (entity) — the guide notes that GitHub surfaces `README.md` over `index.md`
  - fact: The guide states that a `README.md` in `docs/` would be surfaced by GitHub over `index.md` and break the hub.

## Contradictions

Not checked against existing wiki content.