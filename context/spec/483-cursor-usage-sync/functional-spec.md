# Functional Specification: Faster Cursor CLI sync

- **Roadmap Item:** [#484](https://github.com/AlexanderMakarov/llm-wiki/issues/484) — Reduce time spent refreshing Cursor CLI token coverage
- **Status:** Completed
- **Author:** 4ellendger

## 1. Overview and Rationale

A wiki with a large Cursor CLI history can spend minutes refreshing token coverage at the end of a sync, even when there are no new conversations to import. Users should get the same token reporting with less time spent waiting for sync to finish.

## 2. Functional Requirements

- Sync must spend less time refreshing token coverage for a large Cursor CLI history.
  - [x] Given a large Cursor CLI history with usage available for some conversations and no new conversations to import, when the operator syncs it, the coverage refresh finishes faster than on the previous version with the same input.
- Token reporting must remain accurate for the same input.
  - [x] Given a fixed set of Cursor CLI conversations and usage, when the operator syncs equivalent vaults with the previous and updated versions, the reported token totals and coverage counts match.
- Each sync must pick up newly available usage.
  - [x] Given a previously synced conversation with missing token usage, when usage becomes available and the next sync runs in the same continuously running tool, the refreshed coverage includes that conversation's usage.

## 3. Scope and Boundaries

### In Scope

- The time spent looking up Cursor CLI usage while syncing, including the coverage refresh.
- Token reporting accuracy and freshness across repeated syncs.

### Out of Scope

- Skipping unchanged sessions during the coverage refresh.
