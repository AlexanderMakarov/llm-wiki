# recall, 2026-12-28

> Superseded by `2026-12-28-recall-full`. This run stopped agents after three other tool calls, so late lookups are missing. It also counted search calls without a search word (`{}`) as failed first searches.

- Model: sonnet (claude-sonnet-5-6)
- Claude Code: 2.1.358 (Claude Code)
- Old: `origin/main` at `31f33c956d28`
- New: working tree at `2011b6042975`
- Vault: `demo/` as of `9f3cd8a21922`
- Runs per prompt: 1

## Summary

| group | old looked | new looked | old found | new found | old found 1st search | new found 1st search |
| --- | --- | --- | --- | --- | --- | --- |
| recall, all | 30% (3/10) | 60% (6/10) | 100% (3/3) | 100% (6/6) | 33% (1/3) | 67% (4/6) |
| recall, cue: past | 67% (2/3) | 100% (3/3) | 100% (2/2) | 100% (3/3) | 0% (0/2) | 100% (3/3) |
| recall, cue: none | 0% (0/6) | 33% (2/6) | n/a | 100% (2/2) | n/a | 0% (0/2) |
| recall, cue: named | 100% (1/1) | 100% (1/1) | 100% (1/1) | 100% (1/1) | 100% (1/1) | 100% (1/1) |
| near-miss | 0% (0/10) | 0% (0/10) | - | - | - | - |

- found: share of the runs that looked. Near-misses stop at the first lookup.
- old: came first: skill 33% (1/3), tool 67% (2/3), file 0% (0/3); errors 0; spend $0.51
- new: came first: skill 17% (1/6), tool 83% (5/6), file 0% (0/6); errors 0; spend $0.50
- total: 40 of 40 runs, spend $1.01

## Prompts

```text
Search words per prompt (runs split by |, * = returned an expected page):

totals-off-again (recall, cue: past)
  old: looked 100% (1/1), found 100% (1/1): "{}", "pocket-ledger"*
  new: looked 100% (1/1), found 100% (1/1): "pocket-ledger"*

what-is-sam (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

same-author-keys (recall, cue: past)
  old: looked 0% (0/1)
  new: looked 100% (1/1), found 100% (1/1): "paper-notes"*

aws-all-regions (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

migration-steps (recall, cue: past)
  old: looked 100% (1/1), found 100% (1/1): "{}", "trailhead"*
  new: looked 100% (1/1), found 100% (1/1): "migrat"*

disk-busy (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

reconnect-constants (recall, cue: none)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

folder-sizes (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

slow-first-tab (recall, cue: none)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

save-to-wiki (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

drop-offset (recall, cue: none)
  old: looked 0% (0/1)
  new: looked 100% (1/1), found 100% (1/1): "{}", "offset"*

analyzer-help (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

device-interval (recall, cue: none)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

package-size (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

webp-photos (recall, cue: none)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

roadmap-content (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

job-request-id (recall, cue: none)
  old: looked 0% (0/1)
  new: looked 100% (1/1), found 100% (1/1): "{}", "trailhead"*

convert-prices (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)

two-rules-match (recall, cue: named)
  old: looked 100% (1/1), found 100% (1/1): "pocket-ledger category rules: which wins when two rules match"*
  new: looked 100% (1/1), found 100% (1/1): "pocket-ledger"*

alphabet-detection (near-miss)
  old: looked 0% (0/1)
  new: looked 0% (0/1)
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
