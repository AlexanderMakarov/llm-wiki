# Flow log — filler `## Contradictions` on document pages

## diagnose
- symptom: v2.5.0 demo docs refresh synthesized 31 docs; 22 pages carried a `## Contradictions` section, strict lint (`--fail-on-warnings`) failed the release gate
- content: mostly checks the model ran and cleared ("These are consistent", "no conflict is recorded", "a documentation gap rather than a conflict")
- root cause 1: `document_page.md` (#308, unreleased) listed `## Contradictions` inside the "Produce ONLY the body sections below" block, so the model treated it as mandatory and filled it with its checks
- root cause 2: `contradiction_detection` filler detection is whole-section; bullets of the form "X says … while Y says …, these agree" hit the affirmative cue `says … while … says`

## fix
- prompt: Contradictions moved to an optional block appended only on a real conflict; rule 6 says never record cleared checks, agreeing pairs, or documentation gaps
- lint: a bullet list where every bullet disclaims a conflict is filler; one real bullet keeps the page flagged
- tests: verbatim bullets from the demo re-synth in `tests/test_contradiction_filler.py`; prompt rule strings in `tests/test_document_synth_prompt.py`
- CHANGELOG: existing unreleased #308 entry rewritten (no new *Fixed* entry)

## verify
- old prompt, 31 demo docs: 22 pages with the section; lint change alone clears 7
- new prompt, same 31 docs re-synthesized (copy vault): 4 pages with the section, 2 after the lint change; both remaining are real doc defects (prompt-caching version timeline, slash-commands file count), fixed separately in docs

## local-review
- separate-agent review: a disclaimer phrase anywhere in a bullet made it filler, hiding "Both agree on X, but section 3 says 10 while section 7 says 20" (flagged on main) — regression
- fix: a bullet is filler only when its last disclaimer has no contrast (`but`, `however`, `yet`, `while`, `only if`, `unless`, `:` …) after it; any non-bullet paragraph leaves the section to the whole-section checks
- reviewer's 8 cases are must-flag tests; prompt drops "Most documents have none."
- demo copy re-lint unchanged: 2 warnings, both real
