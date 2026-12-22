---
title: "Lint Rules"
type: concept
status: candidate
tags: []
sources: [2026-12-22-writing-a-new-adapter, 2026-12-22-architecture, 2026-09-28-command-cheatsheet-01, 2026-12-20-coding-standards-tests-and-quality-agent-facing, 2026-12-22-configuration-reference, 2026-12-22-configuration, 2026-09-28-feature-matrix-every-feature-across-the-15-prior-implementations-02, 2026-12-22-llmwiki-documentation, 2026-12-06-lint-rule-severities, 2026-12-21-wikilink-resolution, 2026-12-22-cache-tiers-load-priority-frontmatter, 2026-12-22-cli-reference, 2026-12-22-mcp-server-tool-reference, 2026-12-22-page-kinds, 2026-12-22-slash-commands-reference, 2026-12-22-synthesis-cost-what-you-pay-per-page-and-why, 2026-12-22-ui-reference, 2026-12-22-docs-style-guide, 2026-09-28-00-quickstart-walkthrough, 2026-09-28-08-synthesize-wiki-pages-with-ollama, 2026-12-22-upgrade-guide]
last_updated: 2026-12-22
---

# Lint Rules

the 17 wiki quality rules; names match `## <rule>` headings and CLI reference

## Key Facts

- `disabled_rules` only turns rules off entirely; severity cannot be re-graded per wiki. 2026-09-28-configuration-reference-07
- 17 rules categorized into error (4), warning (9), and informational (4) levels [[2026-12-06-lint-rule-severities]]
- `--json` includes `ran` so partial `--rules` runs are not mistaken for full scans. 2026-10-01-cli-reference-04

## Connections

Named by 21 source page(s), which is the evidence that
justified this candidate:

- [[2026-12-22-writing-a-new-adapter]]
- [[2026-12-22-architecture]]
- [[2026-09-28-command-cheatsheet-01]]
- [[2026-12-20-coding-standards-tests-and-quality-agent-facing]]
- [[2026-12-22-configuration-reference]]
- [[2026-12-22-configuration]]
- [[2026-09-28-feature-matrix-every-feature-across-the-15-prior-implementations-02]]
- [[2026-12-22-llmwiki-documentation]]
- [[2026-12-06-lint-rule-severities]]
- [[2026-12-21-wikilink-resolution]]
- [[2026-12-22-cache-tiers-load-priority-frontmatter]]
- [[2026-12-22-cli-reference]]
- [[2026-12-22-mcp-server-tool-reference]]
- [[2026-12-22-page-kinds]]
- [[2026-12-22-slash-commands-reference]]
- [[2026-12-22-synthesis-cost-what-you-pay-per-page-and-why]]
- [[2026-12-22-ui-reference]]
- [[2026-12-22-docs-style-guide]]
- [[2026-09-28-00-quickstart-walkthrough]]
- [[2026-09-28-08-synthesize-wiki-pages-with-ollama]]
- [[2026-12-22-upgrade-guide]]
