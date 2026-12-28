# Why agents skip the wiki

Finding of the spike in [#394](https://github.com/AlexanderMakarov/llm-wiki/issues/394), 2026-12-28.

**Short answer:** agents skip the wiki because nothing they see at the right moment tells them to look. It is not because search fails. Better wording helps. It does not solve the case where the code alone seems to answer the question.

## Evidence

**Real use, one machine.** In 13% of interactive sessions the user's words suggested earlier work. The skill and the tools were on offer, and the agent searched the wiki in 10% of those sessions. It never loaded the recall skill.

**Controlled test.** `scripts/agent_eval/` runs the same prompts with the old and the new wording on the demo vault. Sonnet, 20 prompts, three runs each ([results](../../scripts/agent_eval/results/2026-12-28-recall-full.md)):

| Looked in the wiki | Old | New |
|---|---|---|
| Should look, all | 50% | 70% |
| - the prompt mentions the past | 67% | 100% |
| - the prompt gives no hint | 33% | 50% |
| - the prompt names llmwiki | 100% | 100% |
| Should not look | 0% | 0% |

The whole gain comes from two of the ten recall prompts, which went from never to always. No prompt got worse. The right page was in the results of every run that looked.

## Hypotheses

| Hypothesis | Verdict | Why |
|---|---|---|
| Wrong skill shape | Supported in part | The old skill told agents to read vault files and never named the MCP tools. But most agents go straight to the tool: in the test, 76% of the new runs that looked did not load the skill first. |
| Trigger underfires | Supported | New descriptions alone raised lookups from 50% to 70%. |
| Low-payoff vault | Not settled | In the measured vault 94% of the pages are session summaries. The test uses the demo vault, so it says nothing about this. |
| Literal match misses | Supported, but a different problem | In real use 35% of one-word searches found nothing, and 57% of longer ones. For 39% of the missed phrases one page holds all the words, not side by side. This hurts after an agent looks. It does not stop it from looking. |
| Naming | Not settled | Not tested. Agents found the tools under their present names. |
| Pull memory class | Supported in part | Three prompts were never looked up with either wording. The agent read the code, had an answer, and saw no reason to look. Memex was not measured. |

## Levers, by expected effect

1. **Skill description.** Always in context, so it is the only text that can prompt a lookup before the tools are loaded.
2. **Tool descriptions.** Seen only after Claude Code loads the tools, but most agents use them without the skill. The test changed both texts together and cannot separate them.
3. **Search quality** ([#392](https://github.com/AlexanderMakarov/llm-wiki/issues/392), [#390](https://github.com/AlexanderMakarov/llm-wiki/issues/390)). Helps lookups that already happen.
4. **Curation.** No evidence yet either way.

## Compared with Memex

[Memex](https://github.com/nicosuave/memex) ships a `memex-search` skill.

| | llmwiki | Memex |
|---|---|---|
| When to use | Whenever the answer may depend on past work | Historical investigations, or as a fallback when native history tools fall short |
| Tools | MCP first, files as a fallback | MCP or command line, same steps |
| Search | One distinctive word, one retry | Several query views, lexical, hybrid, or semantic |
| Skill length | About 30 lines | A long manual |

Memex puts its effort into searching well after the agent decides to look. It has the same open problem before that point.

## Rewrite, not a second skill

`llmwiki-query` was rewritten under its old name. A second skill would compete with it for the same requests and add its description to every session. Keeping the name also lets `install-agent-kit` replace the old file. Sync and ingest use other skills, so they are not affected.

## Blank search calls

In 31% of the test runs that looked, with either wording, a `wiki_search` call named nothing to search for. The agent calls the tool before Claude Code has loaded its parameters. In a [separate check](../../scripts/agent_eval/results/2026-12-28-blank-search-check.json) this happened in half of the runs with deferred tools, and in none with the tools loaded up front.

The server rejects the call, Claude Code answers with the parameters, and the next search worked every time. The cost is one wasted call. Loading the tools up front would add tokens to every session, so nothing was changed.

## Limits

- The real-use figures come from simple word matching on one machine. They show scale, not exact rates.
- The test project is clean and small. Compare old with new, not with real use.
- The demo vault is small, and most searches used a project name. The right page was one of 3 to 19 listed. In a large vault a project name matches far more pages, so the test says little about search quality.
- One model and one client. Cursor and Codex get the same skill, untested.
- The near-misses hold little ordinary coding, so needless searches while coding are not well covered.
- Runs stop once the page is found, so answers were not scored. In a few full runs, answers used the page but often did not name it unless the skill was loaded.

## Next

The follow-up issue is linked from [#394](https://github.com/AlexanderMakarov/llm-wiki/issues/394). Test any new wording with `scripts/agent_eval/` before it ships.
