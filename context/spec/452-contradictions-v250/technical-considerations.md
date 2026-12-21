# Technical Specification: Contradictions — honest, non-blocking (v2.5.0)

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

One Python constant holds the fixed sentence `Not checked against existing wiki content.`. The synth prompts state it verbatim (a test asserts they match the constant). Synth code guarantees every source page has a `## Contradictions` section. The lint rule compares section bodies against the exact string and reports at `info` severity. No regex judges model prose anywhere. The full semantic design is #454.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### Fixed sentence constant

- A single module-level constant (e.g. `NOT_CHECKED_SENTENCE`) in a small shared module under `llmwiki/` (e.g. `llmwiki/contradictions.py`), imported by synth and lint. No other copies in Python code.

### Prompts

- `llmwiki/synth/prompts/source_page.md`: the template's `## Contradictions` example shows the fixed sentence as the "nothing recorded" result. Rule 6 says: when the source conflicts with wiki content, record BOTH claims and never silently overwrite; otherwise write exactly the fixed sentence.
- `llmwiki/synth/prompts/document_page.md`: same template and rule. Remove the `(internal)` bullet and the rule-6 internal-contradiction text (#308), and renumber the rules after it.

### Synth guarantee

- In `_build_source_page` (`llmwiki/synth/pipeline.py`), right after `_dedupe_connections`, so it covers single- and multi-chunk pages after stitching:
  - Section missing or empty → append `## Contradictions` with the fixed sentence.
  - Section holds the fixed sentence plus other content (multi-chunk stitch union) → drop the exact fixed-sentence line, with or without a list marker.
  - Any other body is kept as written. Model filler like "None identified." is not rewritten (that would need the classifier being removed).

### Lint rule `contradiction_detection`

- File: `llmwiki/lint/rules/contradiction_detection.py`. Severity `info`; the existing exit-code logic never fails on info, including `--fail-on-warnings`.
- Delete the whole filler classifier (all regexes and helpers).
- Classification per page, by exact string comparison after trimming whitespace and an optional single list marker:
  - Source pages (`type: source`; stub/pending-sentinel source pages skipped): **missing** when there is no section, **review** when the body is not exactly the fixed sentence.
  - Other pages: **review** only when a non-empty section is not the fixed sentence; a missing section is fine.
- Output: **one summary finding** per lint run when anything matches, not one per page. The message carries the counts (N missing, N to review) and the first few page paths. The finding's page field points at the first affected page, or follows whatever convention other aggregate findings use.
- `llmwiki/lint/rules/__init__.py` docstring and `llmwiki/doctor/lint_fold.py` human-fix text reworded: these pages were not checked against wiki content or record a conflict to review; nothing fails.

### Docs and guidance

- Agent kit (`llmwiki/agent_kit/`): `commands/wiki-ingest.md`, `wiki-lint.md`, `wiki-sync.md`, `wiki-update.md`, `wiki-reflect.md`, `skills/llmwiki-ingest/SKILL.md`, `skills/llmwiki-sync/SKILL.md`.
- `.kiro/steering/page-format.md`, `.kiro/steering/verification-rules.md`, `examples/obsidian-templates/source-template.md`.
- `docs/reference/cli.md` (lint rule list and the contradiction paragraph), `docs/reference/slash-commands.md`, `docs/maintainers/principles.md`, `docs/architecture.md`. Check `docs/feature-matrix.md`.
- `CLAUDE.md` and `AGENTS.md`: the page template, the ingest step, and hard rule 2 describe the always-present section, the fixed sentence, both claims kept, and info-only lint.
- `CHANGELOG.md`: an Unreleased entry for #452. Edit the unreleased #308 entry to drop "internal contradictions".

### Demo

- No re-synth and no demo page edits. Demo lint gains one info summary line. `scripts/release_demo_gate.py` stays unchanged. Demo raw docs that quote the old "non-filler" text refresh with the next demo refresh.

---

## 3. Impact and Risk Analysis

- **System dependencies:** lint severity/exit-code handling (unchanged), synth body assembly and chunk stitching, the agent kit installed into user `~/.claude`, the demo release gate.
- **Risk: models ignore the exact sentence** and write their own filler. Mitigation: those pages are counted in the info summary; #454 owns migration and normalization.
- **Risk: stitch union keeps both a real conflict and the fixed sentence.** Mitigation: the synth guarantee drops the sentence when other content exists.
- **Risk: the summary finding hides which pages need attention.** Mitigation: the message lists the first few paths and the counts; `lint --json` keeps the same finding.
- **Risk: stub source pages counted as missing.** Mitigation: skip them, reusing the stub detection the synth pipeline already has.
- **Compatibility:** no vault migration and no new warnings or errors for v2.4.0 vaults.

---

## 4. Testing Strategy

- Delete `tests/test_contradiction_filler.py` (it only tests the removed classifier).
- `tests/test_lint_rules.py`: replace the filler cases. Fixed sentence → no finding; missing section on a source page → counted; other body → counted; non-source page without a section → not counted; one summary finding at `info`; CLI `lint --fail-on-warnings` exits 0 with only this finding. Update the `run_all` test that expected the old warning on an untyped page.
- Synth: section inserted when the model omits it; the fixed sentence is dropped when stitched next to real bullets; other bodies are kept verbatim.
- Prompts: both prompts contain the constant verbatim. `document_page.md` has no `(internal)` and no internal-contradiction rule (update `tests/test_document_synth_prompt.py`, and remove the internal-contradiction fixture and its expectation in `tests/fixtures/docs_synth/`).
- Gates: `ruff check llmwiki tests scripts` and `python3 -m pytest tests/ -q`. Run `python3 -m llmwiki lint --vault demo --fail-on-warnings` (or the demo gate's lint step) to confirm exit 0.
