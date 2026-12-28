# Technical Specification: Agents recall past work without being told to

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

Rewrite one Markdown skill, add one maintainer script that measures when it fires, and write one maintainer page with the finding. The server changes only in what it tells the agent about search and read. No new dependency, no hook, no server instructions.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### Skill: `llmwiki/agent_kit/skills/llmwiki-query/SKILL.md`

- **Name:** unchanged, so `install-agent-kit` replaces the old file. A copy the user edited is kept as `.bak`, as today.
- **Description:** the user's own text. It triggers when llmwiki is named as a source, or when the answer may depend on past work with agents. It skips general knowledge and self-contained tasks. It is shorter than today's.
- **Search:** `wiki_search` with one distinctive word. If the agent searched a phrase and it missed, it tries the most distinctive word once. If a single word missed, it stops. No synonyms, no `mode=extract` step.
- **Read:** `wiki_read_page` on the best one to three pages.
- **Deferred tools:** if the client lists the tools by name only, load them first.
- **Fallback:** without the MCP tools, resolve the vault and search the files.
- **Answer:** cite pages; say plainly when nothing was found; mark general knowledge as such.
- **Writes:** none by default. A synthesis page only after the user agrees.

### Command: `llmwiki/agent_kit/commands/wiki-query.md`

Uses the same search steps, then keeps its save prompt and its `wiki/log.md` line.

### Why the search step is this short

The search step does not make agents look in the wiki more often. Only the skill description and the tool descriptions can do that. The search step affects whether a lookup that already happened finds the page.

Replaying the missed searches from real use against the vault gives:

| Missed search | What the vault holds |
|---|---|
| Phrase of several words | In 39% of cases one page contains all the words, just not side by side. In 63% the phrase has a rare word that is in the vault. |
| Single word | In 52% of cases the word is absent. The rest are in the vault today; pages added since the search may explain them. |

So a missed phrase does not mean the vault lacks the topic, and one more search is worth it. After a missed single word nothing in the data supports digging. Agents also retry on their own after 70% of misses.

### Search and read tools: `llmwiki/mcp/server.py`

Follows the [MCP tool guide](https://modelcontextprotocol.info/docs/tutorials/writing-effective-tools/): say what the tool does, when to use it, and when to use its neighbour, in the user's words.

| Tool | Change |
|---|---|
| `wiki_search` | Description: finds the user's earlier decisions, fixes, preferences, and sessions across projects; matches text literally, so one distinctive word works best; read a hit with `wiki_read_page`; changes nothing; states the result cap. Declare `required: []`. |
| `wiki_read_page` | Description: opens one page when the path is known; use `wiki_search` to find the path; the path is relative to the vault, not "the repo root". |
| Both | `annotations.readOnlyHint: true`. Without it the protocol's default says a tool may be destructive. |
| `wiki_search` text result | When a phrase finds nothing, one line says that phrases match literally and suggests one distinctive word. This reaches agents that never load the skill. The JSON format does not change. |

The names already follow the guide (`wiki_` plus a verb), so they stay. The other four tools are out of scope.

### Trigger test: `scripts/agent_eval/run.py`

Prompts live in `scripts/agent_eval/prompts/recall.json`: 10 that should lead to a search and 10 that should not. The ten near-misses are the user's real requests. The ten recall prompts keep the user's real phrasing but ask about the invented projects of the demo vault. Six of the recall prompts give no hint of past work, three do, and one names llmwiki. All prompts serve one purpose: to check whether the agent looks, and how well it searches.

The temporary vault is a copy of the tracked `wiki/` and `raw/` files of the repository's demo vault, `demo/`. Each recall prompt lists the demo pages that answer it, as patterns, because demo file names carry dates that change with each release.

| Option | Meaning |
|---|---|
| `--baseline REF` | Git ref for the old wording. Default `origin/main`. |
| `--runs N` | Repeats per prompt. Default 3. |
| `--workers N` | Parallel runs. Default 6. |
| `--model NAME` | Default `sonnet`. |
| `--max-tokens N` | Start no run once this many tokens are used. Default 10,000,000. |
| `--save NAME` | Add one row per run to `scripts/agent_eval/results.csv`. |

Each run:

1. Uses a temporary project holding only the skill version under test, and a copy of the demo vault. All runs of one version share it, so they share the prompt cache.
2. Starts `claude -p` with project settings only, only the llmwiki server, no session saved, a spending cap, and no shell, edit, or web tools.
3. Binds the server to the temporary vault explicitly, so `config.json` and the real vault are never read. Telemetry is off.
4. Records whether the agent looked: a call to the skill, `wiki_search`, or `wiki_read_page`.
5. For the first group, also records the search words and whether an expected page came back. It stops once the page is found, after three searches without it, or after eight other tool calls. A search call without a search word is counted apart. A prompt of the second group stops at the first lookup.

A failed or timed-out run is an error, never "did not look". So is a run that loaded any plugin or MCP server of the user. The output compares old and new: share of runs that looked, share of those that found the page, and the search words per prompt. The script is not in CI or the wheel.

### What the agent sees

The request Claude Code sends was captured with a local stand-in server. With project settings only, one explicit MCP server, and auto-memory off, it holds no user plugins, skills, MCP servers, or `CLAUDE.md`. Claude Code's built-in skills stay, as in real use.

### Cost

Claude Code caches the prompt by itself. Three measured Sonnet runs in one shared project:

| Run | Cost |
|---|---|
| First prompt | $0.044 |
| Same prompt again | $0.022 |
| Different prompt | $0.041 |

So the script finishes the first repeat of a prompt, then starts its other repeats in parallel. Different prompts run in parallel too. Only the input is cached; every repeat still produces its own answer.

The test is 120 runs of about 60,000 tokens each, most of them cached. The script counts tokens, not money, because prices change. It starts no new run once the total reaches `--max-tokens`. Cost comes only from the agent's own report; a run stopped early reports none.

### If the result falls short

Stop and show the user. Another round needs a new approval.

The old side is measured with the old tool descriptions as well, so the comparison covers what a user gets by upgrading.

### Finding: `docs/maintainers/AGENT-RECALL.md`

Verdict per hypothesis, ranked levers, Memex comparison, rewrite-or-new decision, method and limits. Percentages only. Linked from `docs/maintainers/README.md`.

### Other documentation

`docs/reference/slash-commands.md`, `docs/reference/mcp.md`, and `CHANGELOG.md` with a release note that says to re-run `install-agent-kit`.

### Follow-up issues

Reuse #390 and #392. File new issues only for recommendations no open issue covers.

---

## 3. Impact and Risk Analysis

- **Over-triggering:** a broader description could search on unrelated tasks. The second prompt group measures it.
- **Clean-room bias:** a temporary project has few competing skills and no long history, so scores will be higher than in real work. The page says so and compares old with new, not with real usage.
- **Small sample:** 20 prompts show a large change, not a small one. The page says so.
- **Client support:** the server speaks an older protocol revision that predates tool annotations. Clients that do not know the field ignore it.
- **No gain:** if the old wording already scores as high, the page reports that and names the next lever.
- **Other agents:** the test drives Claude Code only. Cursor and Codex get the same skill, untested.
- **Existing installs:** users keep the old skill until they re-run `install-agent-kit`.

---

## 4. Testing Strategy

- `pytest`, without calling an AI: the shipped skill names the search and read tools and has no log step; `/wiki-query` still logs; the prompt set has both groups at the required size.
- `pytest` for the script with a fake `claude`: trigger detection, errors kept apart from misses, and the server bound to the temporary vault.
- `pytest` for the server: a missed phrase returns the hint, a missed single word does not, and JSON output is unchanged; both tools are marked read-only.
- One real trigger test, old against new, three runs per prompt.
- One end-to-end check on the temporary vault: a question it can answer is answered with a page named, a question it cannot answer is reported as not found, and no vault file changes. **Not done:** the paid runs stop when the page is found. Left for the follow-up issue.
- `ruff`, full `pytest`, and the agent-kit Markdown lint that CI runs.
