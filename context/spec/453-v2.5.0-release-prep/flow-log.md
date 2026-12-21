# Flow log — #453 v2.5.0 release prep

## #451 stale reference docs — diagnose
- source: v2.5.0 demo docs refresh; with the fixed document prompt, two doc pages kept a real `## Contradictions`
- `docs/reference/prompt-caching.md`: status line said "scaffold (v1.1.0)… backend lands in v1.2" while the batch section said the batch helpers were removed in v1.4.0; the rate table (Haiku input 0.80) no longer matched `llmwiki/model_pricing.csv` (1.0)
- `docs/reference/slash-commands.md`: `/wiki-init` seeds "nine navigation files" but lists six; `llmwiki init` writes index, log, overview plus six navigation files

## #451 fix
- prompt-caching: current status (helpers + estimator + rate card; no Anthropic HTTP backend), batch section says there is none, rate card points at the CSV instead of a copied table
- slash-commands: "six navigation files"
- review follow-up: name the `cursor_cli` backend; drop the duplicate "never shipped" batch bullet
- issue link: Relevant to #453
