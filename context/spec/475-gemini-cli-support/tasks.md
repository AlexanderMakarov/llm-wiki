# Tasks: Complete Gemini support (Antigravity CLI and Gemini CLI)

- [x] **Slice 1: Conversations from both tools import as complete pages**
  - [x] Rewrite `llmwiki/adapters/contrib/gemini_cli.py`: exact discovery, both loaders, normalization, tokens, title, slug, sub-agent and scripted-run hooks (tech 2.1–2.5). **[Agent: general-purpose]**
  - [x] Add synthetic fixtures, Markdown snapshots, adapter tests, and a `sync` round trip. Replace scaffold assertions in existing tests. **[Agent: general-purpose]**
  - [x] Verify: adapter tests pass; each new rule's test fails when the rule is removed. **[Agent: general-purpose]**

- [x] **Slice 2: `/wiki-*` commands install as skills**
  - [x] Add `--commands-as-skills` to `install-agent-kit`, remember it in the manifest, keep doctor heal working (tech 2.6). **[Agent: general-purpose]**
  - [x] Test conversion, manifest memory, and prune. Document the flag in `docs/reference/cli.md`. **[Agent: general-purpose]**

- [x] **Slice 3: Readers see one Gemini story**
  - [x] "Gemini" label, Tokens coverage text, and `agy` launcher on Home, with tests (tech 2.7). **[Agent: general-purpose]**
  - [x] Add `GEMINI.md`; update every doc named in tech 2.7 and `CHANGELOG.md`. **[Agent: general-purpose]**

- [x] **Slice 4: Feature testing and live check**
  - [x] Sync the real `~/.gemini` into the throwaway vault; compare token sums with the transcripts; sync twice for no duplicates. **[Agent: general-purpose]**
  - [x] Build the site and check Home and Analytics in a browser. **[Agent: general-purpose]**
  - [x] Run `ruff check llmwiki tests scripts` and the full `pytest` suite. **[Agent: general-purpose]**
