---
name: llmwiki-query
description: Use when llmwiki or llm-wiki is mentioned as knowledge source. Use when the right answer, preferences or next step may depend on the user's past work in agents — an earlier decision, fix, preference, or failed attempt that the code and this chat do not explain. Skip general knowledge and self-contained tasks.
---

# llmwiki-query

The user's wiki holds their earlier decisions, fixes, preferences, and sessions across projects. Look there before you answer or act, then continue with the task.

## Search

1. If `wiki_search` and `wiki_read_page` are listed by name only, load them first.
2. Call `wiki_search` with `term` set to one distinctive word, such as a tool, feature, or error name. Matching is literal.
3. If nothing matches:
   - After a phrase of several words, search once more with its most distinctive word.
   - After a single word, stop. The wiki has nothing on this.
4. If many pages match, try a rarer word before you page through results with `offset`.
5. Open the best one to three pages with `wiki_read_page`. Do not answer from search lines alone. In a long session, pass `start_line` with a line number from the search.

**Without these MCP tools only:** resolve the vault as the `llmwiki-sync` skill describes, then search and read the files under its `wiki/` by the same rules. If no vault resolves, say so and continue without it.

## Answer

- Keep it as short as the question allows. Cite each page you used as a `[[wikilink]]`.
- If the wiki has nothing, say so in one line. Never invent a page or a past decision.
- If you then answer from general knowledge, say that it is not from the wiki.

## Save only on request

A lookup changes nothing in the vault. If the answer is worth keeping, ask first. Only after the user agrees, resolve the vault as the `llmwiki-sync` skill describes and write `<vault>/wiki/syntheses/<slug>.md` with `type: synthesis`, `title`, and `sources` in the frontmatter, then `## Answer` and `## Sources consulted`. If no vault resolves, say so and write nothing. Never create `wiki/` in the current project.
