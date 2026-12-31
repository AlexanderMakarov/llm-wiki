# Technical Specification: Faster Cursor CLI sync

- **Functional Specification:** [functional-spec.md](./functional-spec.md)
- **Status:** Completed
- **Author(s):** 4ellendger

## 1. High-Level Technical Approach

Create an in-memory read cache for each `convert_all` invocation. Reuse parsed Cursor usage data across session conversion, usage patching, and the final coverage refresh. Index the hook log by conversation ID and reuse the conversation lookups already stored in the ledger and API caches.

## 2. Proposed Solution

- **Lifetime.** Open a fresh, context-local cache at the shared sync entry point in `llmwiki/convert.py`. Release it on normal return, early return, or exception. Keep direct callers outside sync on the existing read path.
- **Hook log.** In `llmwiki/cursor_token_events.py`, share the conversation index between per-session reads and the bulk lookup used for API patching. Use the existing JSONL parser and usage mapping to preserve row order, generation deduplication, and conversation ID handling.
- **Ledger and API.** Reuse the existing JSON loaders for read-only consumers in `llmwiki/cursor_usage_ledger.py` and `llmwiki/cursor_usage_api.py`. Keep write callers on their own mutable data. Conversion and patching continue to prefer native store usage, then hook usage, then the ledger, then the API, as applicable to each caller.
- **File freshness.** Check the source path and its file identity, size, and nanosecond timestamps before reusing a parsed entry. Invalidate entries on append, replacement, deletion, or rewrite. Check the version across parsing so a read that overlaps a write does not become a reusable result. A stable file version is parsed once for shared reads. Sync steps that update a usage file can read and publish a new version independently.
- **Coverage.** Preserve the session discovery and eligibility logic in `llmwiki/migrate_session_tokens.py`. Its sync-time coverage pass uses the same read cache even when all session conversions were skipped.

## 3. Impact and Risk Analysis

- Keep file formats, fallback behavior, token buckets, and existing CLI and configuration contracts.
- Scope entries by path so different vaults and hook paths use their own data. Use fresh scopes for later syncs in the same process.
- Release the in-memory data at the end of sync. Load sources lazily so a sync with no relevant usage lookups avoids parsing their files.

## 4. Testing Strategy

- Drive sync with synthetic Cursor CLI sessions and hook, ledger, and API usage files. Count file parses for small and larger histories, including a sync with no new conversions. The count should depend on file versions and fixed sync steps.
- Compare normalized usage, persisted token totals, and coverage against fixed expectations for the different usage sources and their precedence.
- Run sync twice in one process and add usage between runs. Exercise a source rewrite within a run and verify that the next lookup sees the updated version.
- Run the existing Cursor usage and sync tests, then the repository lint and test gates. Compare the elapsed coverage refresh on equivalent synthetic input for the performance criterion.
