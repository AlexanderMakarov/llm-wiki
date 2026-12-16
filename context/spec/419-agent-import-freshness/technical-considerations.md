# Technical Specification: Per-agent import freshness and explicit unreadable-conversation errors

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Approved
- **Author(s):** 4ellendger

---

## 1. High-Level Technical Approach

Three pieces share one record that `convert_all` writes per adapter on every non-dry-run sync:

1. `convert_all` (`llmwiki/convert.py`) reclassifies "loaded but normalized to nothing" from a quiet `filtered` into `errored` + quarantine. The existing `run_outcomes.sync_failure` then puts it on the Home problems banner with no change there.
2. `convert_all` merges a per-adapter freshness record into the state at `sync.adapters`. The record is inlined into `llmwiki-state.js`, so Home renders the strip in the browser with view-time ages, like the #374 banner.
3. `sync --status` (`llmwiki/sync/status.py`) prints the record plus a live pending count from a discovery pass.

Divergence from the first interview answer ("checked at build"): Home renders from the last sync's record, not a build-time store scan. Ages stay current on every view, demo/CI builds carry no foreign agents, and the build does no store scan. Pending stays CLI-only.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### 2.1 Unreadable classification (`llmwiki/convert.py`)

In the JSONL/`load_records` branch, split today's single `if not records` check:

- `normalized = adapter.normalize_records(loaded)`.
- If `normalized` is empty **and** (`loaded` was non-empty **or** the locator is a file with size > 0) → `errored`: bump the counter, print `error: <name>: …` to stderr, `_quarantine_add(cls.name, str(path), UNREADABLE_REASON)`, do not stamp `sync.files` (so it is retried and the next sync re-evaluates), `continue`.
- Otherwise `filter_records(normalized, drop_types)`; empty → the existing quiet `filtered` path (operator filters, zero-byte files, non-file locators that load nothing).

`UNREADABLE_REASON` is a module constant ("no readable conversation (store format may have changed)"). A later clean convert already calls `_quarantine_clear`. Read-only probe on a real 3,800-source corpus: 0 sources currently hit this branch, so no day-one banner noise.

### 2.2 Per-adapter record (`sync.adapters`)

Shape, keyed by adapter name; ISO-8601 UTC second strings, `""` when unknown:

| key | meaning |
|---|---|
| `last_checked` | when this sync processed the adapter |
| `last_import` | last sync that converted ≥1 session; carried over from the stored record when this run converted none |
| `newest_source` | max `SessionRef.mtime` over this run's candidates (after lookback); carried over when there were none |
| `candidates` | candidates this run |
| `failed` | this run's `errored` count |

- `convert_all` collects per-adapter values in memory and writes them through `save_sync_meta(…, adapters=…)`, which **merges** into `sync.adapters` (a `--adapter openclaw` run updates only openclaw). Written under `--force`, skipped under `--dry-run`.
- `state_store.default_state()` / `_ensure_shape` gain `sync.adapters: {}` (non-dict → `{}`).

### 2.3 Shared logic (`llmwiki/sync/freshness.py`, new)

- `AdapterFreshness` dataclass: name, verdict (`ok` / `pending` / `stale` / `never`), last_import, newest_source, pending, failed, lag_seconds.
- `classify(record, *, pending)`: `stale` when `failed > 0`; else `pending` when `pending > 0`; else `never` when no `last_import`; else `ok`. Lag = `newest_source − last_import` when stale/pending and both are known (`newest_source` alone when never imported).
- `count_pending(adapter_cls, config, files_state, record, now)`: discovery with the effective lookback (same `resolve_effective_since` + `discover_session_refs(since_dt=)` path as `convert_all`; extract a small shared helper in `convert.py` instead of duplicating), counting refs that are not stamped, are settled (older than `live_session_minutes`), and are newer than `last_checked`.
- `format_age(seconds)`: compact `5m` / `3h` / `2d` / `3w`. Used by the CLI only.

### 2.4 `sync --status` (`llmwiki/sync/status.py`)

After the counters table, add an `Agent imports:` table for `select_sync_adapters(config)`: agent, status (`ok` / `pending` / `STALE` / `never`), last import, newest, pending, failed, lag. Discovery errors print `unknown` for that row instead of failing the report. No paths are printed.

### 2.5 Home strip (`llmwiki/raw_docs_site.py`, `llmwiki/render/js.py`, `llmwiki/render/css.py`)

- Mount `<div id="llmwiki-agent-imports" class="agent-imports" hidden></div>` under the Home "Pipeline state" heading.
- JS `agentImportChips(snapshot, nowMs)` → chip models from `snapshot.sync.adapters` (sorted by name); `renderAgentImports(root, snapshot, nowMs)` renders `Agent imports:` + chips, hidden when empty. Chip text: `<name> · imported <age> ago` / `never imported`; stale chips prefix `stale ·` and append `· lag <age>`. Errors go through `window.__llmwikiReportError`. Called next to `renderProblemsBanner`, including the 60 s timer.
- CSS: quiet chips, `.agent-import-stale` uses the danger colour; the text carries "stale" regardless.

---

## 3. Impact and Risk Analysis

- **Behaviour change:** unreadable sources now count as sync errors → partial Sync outcome on Home, non-zero exit under `--fail-on-errors`. Intended; recorded in CHANGELOG.
- **False positives:** a legitimately empty non-zero-byte source would now be an error. Mitigated by keeping configured drop filters and zero-byte files quiet; the probe found none on a real corpus.
- **Status latency:** the pending count re-runs discovery (no record loading). The status command only; Home and build are unaffected.
- **State size:** a few strings per adapter in a state that already inlines `sync.files`.
- **Older writers:** `_ensure_shape` keeps unknown sync keys via `update`; a writer predating this change preserves `sync.adapters`.

---

## 4. Testing Strategy

- `convert_all` (extend the existing parse/R6 tests): a source whose normalize returns nothing → `errored` count, quarantine reason, no `sync.files` stamp, `sync_failure` names the adapter; drop-filter-only and zero-byte sources stay `filtered`; a later readable version clears quarantine and `failed`.
- `sync.adapters` record: written after sync, merged on `--adapter` runs, `last_import` carried over when nothing converted, absent under `--dry-run`.
- `sync --status` (extend `tests/cli/test_observability.py`): STALE row with lag; pending count for an unstamped settled newer source; ok after a clean adapter-only sync; no absolute paths in output.
- Home strip (extend the node-driven pattern of `tests/test_home_problems_banner.py`): chips and stale text from a snapshot; hidden with no adapters; mount present in the dashboard HTML.
