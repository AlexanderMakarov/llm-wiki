# Tasks for Faster Cursor CLI Sync

- [ ] **Slice 1: Reuse Cursor usage lookups throughout sync**
  - [ ] Add scoped, version-aware usage reads to sync and share the conversation lookup data across conversion, token patching, and coverage refresh. Update the Cursor CLI docs and the Unreleased changelog. **[Agent: general-purpose]**
  - [ ] Verify the improvement with equivalent synthetic histories for current main and the change. Compare file reads, elapsed refresh time, and persisted token results. Remove temporary verification artifacts. **[Agent: general-purpose]**

- [ ] **Slice 2: Feature Testing & Regression**

  > Verifies the whole feature end-to-end against functional-spec.md, run after all implementation slices are complete.
  - [ ] Read functional-spec.md acceptance criteria in full. Generate acceptance-level tests that verify the entire feature as a whole — not individual slices. Cover applicable layers (unit for pure logic, integration for service interactions, e2e for user flows) based on the project's testing stack. Write tests with RED validation (must fail before implementation is confirmed done). Annotate each test with `@spec: 483-cursor-usage-sync` and `@regression` if suitable for long-term regression. **[Agent: testing-expert]**
  - [ ] Run all generated tests. All must pass. Fix any failures before proceeding. **[Agent: testing-expert]**
