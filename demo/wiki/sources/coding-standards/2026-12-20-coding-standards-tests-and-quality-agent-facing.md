---
title: "Coding standards — tests and quality (agent-facing)"
type: source
tags: [wiki-add, raw-doc, coding-standards, test-standards, pytest-coverage, cli-test-layout, test-isolation, weak-tests, pytest-conventions, test-coverage-gate, cli-handler-tests, weak-test-patterns]
date: 2026-12-20
source_file: raw/docs/coding-standards/coding-standards-tests-and-quality-agent-facing.md
project: coding-standards
model: 
last_updated: 2026-12-22
---
## Summary

This agent-facing standards document defines how tests and quality checks are written for the `llmwiki/` package and `tests/` directory. It is the canonical detail for agents and maintainers, while human contributors are pointed to `CONTRIBUTING.md` for commands and PR expectations. The document states it is the detailed reference and does not describe itself as binding beyond the repository's own process.

## Key Claims

- CI gates the default unit run (`pytest tests/` with `tests/e2e` ignored and `slow`-marked tests deselected) at 87% line coverage on `llmwiki`; branch coverage is measured and reported but is not a separate fail gate.
- Local runs with `--cov` enforce the 87% floor via `fail_under` only when `--cov-branch` is omitted.
- Playwright E2E tests sit outside the unit coverage number and run in a separate workflow.
- Tests should be consolidated toward a layout that mirrors product code (`tests/cli/`, `tests/render/`, `tests/mcp/`, `tests/adapters/`, `tests/synth/`), and new one-module-per-feature files at `tests/test_<feature>.py` should be avoided when an existing module can absorb the cases.
- New test filenames must not use `test_<digits>_*.py`; legacy files remain until migrated.
- Each test function needs a one-sentence docstring stating the contract behaviour that must hold.
- Tests must not assert on elapsed time, `time.sleep`, or race-prone timing outside `slow`-marked tests; performance runs in a separate CI job without coverage.
- Tests run in an isolated settings sandbox via the `settings_sandbox` fixture; settings paths and `HOME` must not be patched directly, and product code must resolve settings paths at use time.
- A test for a new rule must fail when that rule is removed.
- Tests should not assert on refactor artifacts such as file inventories or module existence; layout is enforced in review, with only a documentation check and a directory-has-modules gate permitted after a layout migration.
- The repo commits no mutation-testing harness and runs no mutation CI job; one-off local mutation runs are allowed, but only ordinary pytest assertions are committed.

## Key Quotes

> "Usefulness beats count. Fewer tests that each guard real behaviour are better than a large suite of duplicates, vacuous asserts, and files that only exist to bump a number." — the stated governing principle for test changes.

> "Line coverage vs mutation score … Do not treat '16 of 54 mutants survived' as 'line coverage is 70%.'" — distinguishes the CI gate metric from mutation results.

## Connections

- [[llmwiki]] (entity) — the project whose `llmwiki/` package and `tests/` directory this standard governs
  - fact: The document applies to work on `llmwiki/` and `tests/`.
- [[Lint Rules]] (concept) — the document's weak-test and layout rules are review-enforced checks on test quality
- [[Claude Code]] (entity) — the document names `.claude/agents/testing-expert.md` as an AWOS QA agent whose steps carry this repo's layout rules
- [[Observability]] (concept) — performance and timing checks run in a separate `performance-budget` CI job without coverage

## Contradictions

Not checked against existing wiki content.