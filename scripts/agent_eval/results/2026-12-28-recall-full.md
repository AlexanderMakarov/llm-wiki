# recall, 2026-12-28

> The branch was rebased after this run. `101cbc75ff0b` is `f02654944` on the branch of #394, with the same skill and tool texts.

- Model: sonnet (claude-sonnet-5-6)
- Claude Code: 2.1.358 (Claude Code)
- Old: `origin/main` at `31f33c956d28`
- New: working tree at `101cbc75ff0b`
- Vault: `demo/` as of `9f3cd8a21922`
- Runs per prompt: 3

## Summary

| group | old looked | new looked | old found | new found | old found 1st search | new found 1st search |
| --- | --- | --- | --- | --- | --- | --- |
| recall, all | 50% (15/30) | 70% (21/30) | 100% (15/15) | 100% (21/21) | 100% (15/15) | 100% (21/21) |
| recall, cue: past | 67% (6/9) | 100% (9/9) | 100% (6/6) | 100% (9/9) | 100% (6/6) | 100% (9/9) |
| recall, cue: none | 33% (6/18) | 50% (9/18) | 100% (6/6) | 100% (9/9) | 100% (6/6) | 100% (9/9) |
| recall, cue: named | 100% (3/3) | 100% (3/3) | 100% (3/3) | 100% (3/3) | 100% (3/3) | 100% (3/3) |
| near-miss | 0% (0/30) | 0% (0/30) | - | - | - | - |

- found: share of the runs that looked. Near-misses stop at the first lookup.
- old: came first: skill 0% (0/15), tool 100% (15/15), file 0% (0/15); blank search calls in 6 runs; cut off before looking 0; errors 0; spend $0.95
- new: came first: skill 24% (5/21), tool 76% (16/21), file 0% (0/21); blank search calls in 5 runs; cut off before looking 0; errors 0; spend $0.92
- total: 120 of 120 runs, spend $1.87

## Prompts

```text
Search words per prompt (runs split by |, * = returned an expected page):

totals-off-again (recall, cue: past)
  old: looked 100% (3/3), found 100% (3/3): "pocket-ledger"* | "pocket-ledger"* | "pocket-ledger"*
  new: looked 100% (3/3), found 100% (3/3): "pocket-ledger"* | "pocket-ledger"* | "pocket-ledger"*

what-is-sam (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

same-author-keys (recall, cue: past)
  old: looked 0% (0/3)
  new: looked 100% (3/3), found 100% (3/3): "paper-notes"* | "paper-notes two papers same author same year citation key collision workaround"* | "paper-notes"*

aws-all-regions (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

migration-steps (recall, cue: past)
  old: looked 100% (3/3), found 100% (3/3): (blank call), "trailhead"* | "migrat"* | (blank call), "trailhead"*
  new: looked 100% (3/3), found 100% (3/3): (blank call), "trailhead"* | "migration"* | "trailhead"*

disk-busy (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

reconnect-constants (recall, cue: none)
  old: looked 100% (3/3), found 100% (3/3): "sensor-mesh"* | (blank call), "sensor"* | "sensor"*
  new: looked 100% (3/3), found 100% (3/3): "sensor-mesh"* | "reconnect"* | "sensor-mesh"*

folder-sizes (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

slow-first-tab (recall, cue: none)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

save-to-wiki (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

drop-offset (recall, cue: none)
  old: looked 100% (3/3), found 100% (3/3): (blank call), "offset"* | (blank call), "offset"* | (blank call), "offset"*
  new: looked 100% (3/3), found 100% (3/3): (blank call), "offset"* | (blank call), "offset"* | (blank call), "offset"*

analyzer-help (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

device-interval (recall, cue: none)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

package-size (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

webp-photos (recall, cue: none)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

roadmap-content (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

job-request-id (recall, cue: none)
  old: looked 0% (0/3)
  new: looked 100% (3/3), found 100% (3/3): "trailhead"* | "trailhead"* | (blank call), "trailhead"*

convert-prices (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)

two-rules-match (recall, cue: named)
  old: looked 100% (3/3), found 100% (3/3): "pocket-ledger category rules: which wins when two rules match, and why"* | "pocket-ledger"* | "pocket-ledger: which category wins when two rules match, and why"*
  new: looked 100% (3/3), found 100% (3/3): "pocket-ledger"* | "pocket-ledger"* | "pocket-ledger"*

alphabet-detection (near-miss)
  old: looked 0% (0/3)
  new: looked 0% (0/3)
```

## Errors

None.

## Texts compared

### skill llmwiki-query

Old:

````text
Answer a question by querying the user's llmwiki. Use when the user asks about their own past work — "what did I decide about X", "what have I been working on", "how did I solve Y", "what's my preferred approach to Z", or any question that the wiki (built from their session history) might answer. Always read the wiki first before falling back to external search.
````

New:

````text
Use when llmwiki or llm-wiki is mentioned as knowledge source. Use when the right answer, preferences or next step may depend on the user's past work in agents — an earlier decision, fix, preference, or failed attempt that the code and this chat do not explain. Skip general knowledge and self-contained tasks.
````

### tool wiki_search

Old:

````text
Unified wiki search. ``mode=match`` (default) finds a literal term in page names and bodies, or lists raw sources when ``list_sources=true``. ``mode=extract`` answers a natural-language question from index, overview, and matching pages. ``mode=filter`` narrows by confidence, lifecycle state, or tag.
````

New:

````text
Find the user's earlier decisions, fixes, preferences, and sessions across all their projects. Use it before answering or acting when the right choice may depend on past work, even if the user does not mention a wiki. Pass `term`: text matches literally, so one distinctive word works best. Then open a hit with `wiki_read_page`. Changes nothing. A term search returns at most 200 pages and 200 matching lines. Other modes: `extract` ranks pages for a question; `filter` lists pages by confidence, lifecycle state, or tag.
````

### tool wiki_read_page

Old:

````text
Return the full content of one wiki or raw page. Path is relative to the repo root (e.g. 'wiki/sources/clever-munching-parnas.md').
````

New:

````text
Open one page of the user's wiki, or one raw session, in full when you know its path. To find the path, use `wiki_search` first. Changes nothing.
````
