Query the llmwiki and synthesise an answer.

Usage: /wiki-query <your question>

`$ARGUMENTS` is the natural-language question. Follow this **Query Workflow**:

1. Call `wiki_search` with `term` set to one distinctive word from the question. If the tools are listed by name only, load them first. If a phrase of several words finds nothing, search once more with its most distinctive word. If a single word finds nothing, stop and say the wiki has nothing on this.
2. Open the best one to three pages with `wiki_read_page`. Only without these MCP tools, resolve the vault as the `llmwiki-sync` skill describes, then search and read the files under its `wiki/`.
3. Synthesise an answer with inline `[[wikilink]]` citations. Quote directly from source pages when helpful. Never invent a page, and mark general knowledge as such.
4. If your answer is substantial (3+ paragraphs), ask the user whether to save it to `wiki/syntheses/<slug>.md`.
5. If the user approves, write the synthesis page using this format:
   ```markdown
   ---
   title: "The question this answers"
   type: synthesis
   tags: []
   sources: [slug-1, slug-2]
   last_updated: YYYY-MM-DD
   ---

   # The question in full

   ## Answer
   ...with [[wikilink]] citations...

   ## Sources consulted
   - [[source-1]]
   - [[source-2]]
   ```
6. Append to `wiki/log.md`, also when nothing was found: `## [YYYY-MM-DD] query | <short question>`
