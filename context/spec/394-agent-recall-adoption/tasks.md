# Tasks — #394 Agents recall past work without being told to

- [ ] **Slice 1: A maintainer can measure when the skill fires**
  - [ ] Add `scripts/agent_eval/run.py`, `scripts/agent_eval/prompts/recall.json`, and tests with a fake `claude`. The author does not see the new wording. **[Agent: python-development:python-pro]**
- [ ] **Slice 2: The recall skill uses the wiki tools and triggers on intent**
  - [ ] Rewrite `llmwiki-query`, update `/wiki-query`, and update the `wiki_search` / `wiki_read_page` definitions and the missed-phrase hint, with tests. The author does not see the prompts. **[Agent: general-purpose]**
  - [ ] Run the trigger test, old against new, Sonnet, three repeats, $6 limit. **[Agent: main context]**
- [ ] **Slice 3: The finding and follow-ups**
  - [ ] Write `docs/maintainers/AGENT-RECALL.md`, update the reference docs and `CHANGELOG.md`, and link or file follow-up issues. **[Agent: general-purpose]**
- [ ] **Slice 4: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [ ] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 394-agent-recall-adoption` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [ ] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
