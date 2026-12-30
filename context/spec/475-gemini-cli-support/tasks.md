# Tasks: Complete Gemini support (Antigravity CLI and Gemini CLI)

- [ ] **Slice 1: Conversations from both tools import as complete pages**
  - [ ] Rewrite `llmwiki/adapters/contrib/gemini_cli.py`: exact discovery, both loaders, normalization, tokens, title, slug, sub-agent and scripted-run hooks (tech 2.1–2.5). **[Agent: general-purpose]**
  - [ ] Add synthetic fixtures, Markdown snapshots, adapter tests, and a `sync` round trip. Replace scaffold assertions in existing tests. **[Agent: general-purpose]**
  - [ ] Verify: adapter tests pass; each new rule's test fails when the rule is removed. **[Agent: general-purpose]**

- [ ] **Slice 2: `/wiki-*` commands install as skills**
  - [ ] Add `--commands-as-skills` to `install-agent-kit`, remember it in the manifest, keep doctor heal working (tech 2.6). **[Agent: general-purpose]**
  - [ ] Test conversion, manifest memory, and prune. Document the flag in `docs/reference/cli.md`. **[Agent: general-purpose]**

- [ ] **Slice 3: Readers see one Gemini story**
  - [ ] "Gemini" label, Tokens coverage text, and `agy` launcher on Home, with tests (tech 2.7). **[Agent: general-purpose]**
  - [ ] Add `GEMINI.md`; update every doc named in tech 2.7 and `CHANGELOG.md`. **[Agent: general-purpose]**

- [ ] **Slice 4: Feature testing and live check**
  - [ ] Sync the real `~/.gemini` into the throwaway vault; compare token sums with the transcripts; sync twice for no duplicates. **[Agent: general-purpose]**
  - [ ] Build the site and check Home and Analytics in a browser. **[Agent: general-purpose]**
  - [ ] Run `ruff check llmwiki tests scripts` and the full `pytest` suite. **[Agent: general-purpose]**
