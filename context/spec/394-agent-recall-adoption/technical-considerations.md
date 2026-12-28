# Technical Specification: Agents recall past work without being told to

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Approved
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

Rewrite one Markdown skill, add one maintainer script that measures when it fires, and write one maintainer page with the finding. The server changes only in what it tells the agent about search and read. No new dependency, no hook, no server instructions.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### Skill: `llmwiki/agent_kit/skills/llmwiki-query/SKILL.md`

- **Name:** unchanged, so `install-agent-kit` replaces the old file. A copy the user edited is kept as `.bak`, as today.
- **Description:** follows the [Agent Skills guide](https://agentskills.io/skill-creation/optimizing-descriptions): imperative ("Use this skill when…"), about what the user wants and not how the skill works, and explicit that it applies even when the user does not name the wiki. It names the boundary: general knowledge and self-contained tasks. Length stays within 20% of today's, far below the 1024-character limit.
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

### Trigger test: `scripts/eval_recall_trigger.py`

Prompts live in `scripts/eval_recall_prompts.json`: 10 `recall: true` and 10 `recall: false`, all invented. The first group varies wording, length, and explicitness, and includes work tasks where the need for recall is not obvious. The second group is near-misses, such as "remember to run the tests" or "what did this commit change". A fixed 60/40 split marks each prompt `train` or `validation`, balanced between the groups.

| Option | Meaning |
|---|---|
| `--baseline REF` | Git ref for the old wording. Default `origin/main`. |
| `--split NAME` | `train`, `validation`, or `all`. Default `all`. |
| `--runs N` | Repeats per prompt. Default 3. |
| `--workers N` | Parallel runs. Default 6. |
| `--model NAME` | Default `sonnet`. |
| `--json PATH` | Also write per-prompt results. |

Each run:

1. Uses a temporary project holding only the skill version under test, and a tiny invented vault. All runs of one version share it, so they share the prompt cache.
2. Starts `claude -p` with project settings only, only the llmwiki server, no session saved, a spending cap, and no shell, edit, or web tools.
3. Binds the server to the temporary vault explicitly, so `config.json` and the real vault are never read. Telemetry is off.
4. Counts a trigger when the agent calls the skill, `wiki_search`, or `wiki_read_page`, and notes which came first. It stops the run there, or after three other tool calls, which counts as no trigger.

A failed or timed-out run is reported as an error, never as "did not trigger". A prompt passes when it triggers in at least half its runs, or in fewer than half for a near-miss. Output is one table: old and new, pass percentage per group and split. The script is not in CI or the wheel.

### Cost

Claude Code caches the prompt by itself. Three measured Sonnet runs in one shared project:

| Run | Cost |
|---|---|
| First prompt | $0.044 |
| Same prompt again | $0.022 |
| Different prompt | $0.041 |

So the script finishes the first repeat of a prompt, then starts its other repeats in parallel. Different prompts run in parallel too. Only the input is cached; every repeat still produces its own answer.

The test is 120 runs, about $3.50 at these rates before the savings from stopping early. The script adds up token use from every run, including stopped ones, and starts no new run once the total reaches `--max-usd` (default 6).

### Tuning the description

Measure the old wording and the first new wording on both splits. If the new one falls short, stop and ask the user before another round. Later rounds use `train` failures only, fix the kind of request, and never copy its words. The round with the best `validation` result wins.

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
- **Small sample:** eight validation prompts show a large change, not a small one. The page says so.
- **Client support:** the server speaks an older protocol revision that predates tool annotations. Clients that do not know the field ignore it.
- **No gain:** if the old wording already scores as high, the page reports that and names the next lever.
- **Other agents:** the test drives Claude Code only. Cursor and Codex get the same skill, untested.
- **Existing installs:** users keep the old skill until they re-run `install-agent-kit`.

---

## 4. Testing Strategy

- `pytest`, without calling an AI: the shipped skill names the search and read tools and has no log step; `/wiki-query` still logs; the prompt set has both groups at the required size and never names the wiki.
- `pytest` for the script with a fake `claude`: trigger detection, errors kept apart from misses, and the server bound to the temporary vault.
- `pytest` for the server: a missed phrase returns the hint, a missed single word does not, and JSON output is unchanged; both tools are marked read-only.
- One real trigger test, old against new, three runs per prompt.
- One end-to-end check on the temporary vault: a question it can answer is answered with a page named, a question it cannot answer is reported as not found, and no vault file changes.
- `ruff`, full `pytest`, and the agent-kit Markdown lint that CI runs.
