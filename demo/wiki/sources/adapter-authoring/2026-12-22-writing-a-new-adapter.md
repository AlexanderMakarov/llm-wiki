---
title: "Writing a New Adapter"
type: source
tags: [wiki-add, raw-doc, adapter-authoring, llmwiki-adapters, cross-platform-paths, adapter-testing, base-adapter-contract]
date: 2026-12-22
source_file: raw/docs/adapter-authoring/writing-a-new-adapter.md
project: adapter-authoring
model: 
last_updated: 2026-12-22
---
## Summary

This guide, titled "Writing a New Adapter," explains how to add support for a new coding agent to llmwiki. It covers the `BaseAdapter` contract (required and optional members), cross-platform path handling, registration via `@register`, a minimal adapter skeleton, the three kinds of tests every adapter needs, and a pre-PR checklist. The document is dated 2026-12-22 and is tagged as a raw doc; it does not state a draft, template, or unofficial status.

## Key Claims

- Every adapter extends `llmwiki.adapters.base.BaseAdapter` and must provide `session_store_path`, `SUPPORTED_SCHEMA_VERSIONS`, and the classmethod `is_available()`.
- Optional overrides include `discover_sessions()`, `derive_project_slug()`, `normalize_records()`, `holds_no_conversation()`, `is_subagent()`, and `description()`, each with a stated default.
- `holds_no_conversation()` is needed for stores with a valid file but no conversation yet (e.g. a session header only); otherwise sync reports records that normalize to nothing as an unreadable-source error.
- Default paths must not be built at import time; they must be resolved at call time (via a classmethod helper) so the test suite's per-test `HOME` sandbox (`settings_sandbox`, #367) applies.
- Adapters must work on macOS, Linux, and Windows, and must never hardcode `/Users/` or `C:\Users\`.
- Adapters register with `@register("<name>")`, and the module must be imported in `discover_adapters()` in `llmwiki/adapters/__init__.py`.
- Every adapter needs three test kinds: a fixture test, a snapshot test of `normalize_records()`, and a graceful-degradation test (missing store, corrupt JSONL lines, unknown record types, empty files).
- The pre-PR checklist requires `llmwiki adapters` to show the new adapter and `docs/multi-agent-setup.md` to be updated.

## Key Quotes

> "Do not build default paths at import time. Evaluating `Path.home()` when the module loads freezes the developer's real home directory" — the reason default-path resolution must happen at call time.

> "Prefer inheriting BaseAdapter.is_available() — it instantiates and reads self.session_store_path. Override only for env-var edge cases" — guidance on when to override availability checks.

## Connections

- [[Adapters]] (concept) — the guide is a how-to for writing a new adapter in the pluggable adapter system
  - fact: Adapters register with `@register` and are loaded via the `discover_adapters()` function in `llmwiki/adapters/__init__.py`.
- [[llmwiki]] (entity) — the project whose adapter interface this guide documents
  - fact: The guide describes adding support for a new coding agent to llmwiki.
- [[Claude Code]] (entity) — the reference agent whose JSONL schema the shared format follows
  - fact: `normalize_records()` is needed when the agent's JSONL schema differs from Claude Code's.
- [[Cross-Platform Paths]] (concept) — the rules for resolving home-relative default paths on macOS, Linux, and Windows
  - fact: Adapters must work on macOS, Linux, and Windows, and defaults are resolved when used rather than at import.
- [[Lint Rules]] (concept) — validation checks that the adapter checklist parallels in spirit
  - fact: Not stated by the document; omitted.

## Contradictions

Not checked against existing wiki content.