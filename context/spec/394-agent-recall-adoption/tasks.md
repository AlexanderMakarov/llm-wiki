# Tasks — #394 Agents recall past work without being told to

- [x] **Slice 1: A maintainer can measure when the skill fires**
  - [x] Add `scripts/agent_eval/run.py`, `scripts/agent_eval/prompts/recall.json`, and tests with a fake `claude`. The author does not see the new wording. **[Agent: python-development:python-pro]**
- [x] **Slice 2: The recall skill uses the wiki tools and triggers on intent**
  - [x] Rewrite `llmwiki-query`, update `/wiki-query`, and update the `wiki_search` / `wiki_read_page` definitions and the missed-phrase hint, with tests. The author does not see the prompts. **[Agent: general-purpose]**
  - [x] Run the trigger test, old against new, Sonnet, three repeats, $6 limit. **[Agent: main context]**
- [x] **Slice 3: The finding and follow-ups**
  - [x] Write `docs/maintainers/AGENT-RECALL.md`, update the reference docs and `CHANGELOG.md`, and link follow-up issues. The new issue is filed after the PR. **[Agent: general-purpose]**
- [x] **Slice 4: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [x] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 394-agent-recall-adoption` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [x] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**

The acceptance tests for slice 4 were written with slices 1 and 2: `tests/test_agent_eval.py`, `tests/mcp/test_tools.py`, and `tests/test_install_agent_kit.py`. The end-to-end check is the paid test.
