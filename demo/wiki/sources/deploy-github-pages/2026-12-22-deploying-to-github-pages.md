---
title: "Deploying to GitHub Pages"
type: source
tags: [wiki-add, raw-doc, deploy-github-pages, github-pages-deploy, pages-workflow, demo-vault, version-check, custom-domain]
date: 2026-12-22
source_file: raw/docs/deploy-github-pages/deploying-to-github-pages.md
project: deploy-github-pages
model: 
last_updated: 2026-12-22
---
## Summary

This document is a how-to guide for publishing the llmwiki site to GitHub Pages, covering workflow setup, the two publishing paths (version-tag/manual `pages.yml` and the cron-driven `demo-session-freshness.yml`), post-deploy version verification, and troubleshooting. It states that the live example is the demo site at alexandermakarov.github.io/llm-wiki. The document itself is not marked as a draft or template.

## Key Claims

- Two workflows publish the same demo URL: `pages.yml` on version tags (`v*.*.*`) and manual dispatch, and `demo-session-freshness.yml` on a cron schedule of `0 4 */6 * *` plus manual dispatch.
- `pages.yml` builds the committed `demo/` vault as of the given ref; the freshness workflow runs offline session generation and does not run synthesis, docs regeneration, or usage regeneration.
- Deploy on every push to `main` is off (#69); the guide says `push:` can be restored if each merge should republish.
- Before `llmwiki build`, a reconcile script runs against the demo vault so Home does not show a false backlog when source pages already exist.
- After each Pages deploy, a check fetches the deployed `manifest.json` and fails the run if its version does not match the checked-out `__version__`.
- The freshness schedule asserts against `main`'s `__version__`, which may be ahead of the last tag release.
- Using real session data requires changing the build vault, committing its `raw/sessions/` and `wiki/`, and setting `"redact_username": true` in that vault's `config.json` first, because `sync` otherwise keeps real home paths.
- No secrets or tokens are required; deployment uses GitHub's built-in `actions/deploy-pages`.

## Key Quotes

> "Deploy on every push to `main` stays off (#69) — restore `push:` only if you want each merge to republish." — states the default publishing trigger behaviour for the release workflow.

> "A green deploy job means GitHub accepted the artifact, not that the site serves it." — explains why the post-deploy version check exists.

## Connections

- [[GitHub Pages]] (entity) — the static hosting service this guide deploys the wiki site to
  - fact: The guide says Pages must be set to Source: GitHub Actions before any run can deploy.
- [[GitHub Actions]] (entity) — the CI service that runs `pages.yml` and `demo-session-freshness.yml`
  - fact: The workflows are triggered by version tags, manual dispatch, and a cron schedule.
- [[llmwiki]] (entity) — the project whose site is being published
  - fact: The workflow runs `llmwiki build --vault demo --out ./site` against the committed demo vault.
- [[Static Site]] (concept) — generation of the browsable HTML site that is deployed
  - fact: The build outputs to `./site`, and a `.nojekyll` file is added so Pages serves `_`-prefixed paths.
- [[Obsidian]] (entity) — not discussed in this document; omitted as incidental.

## Contradictions

Not checked against existing wiki content.