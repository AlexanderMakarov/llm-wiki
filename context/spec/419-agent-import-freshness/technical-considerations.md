# Technical Specification: Per-agent import freshness and explicit unreadable-conversation errors

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Approved
- **Author(s):** 4ellendger

---

## 1. High-Level Technical Approach

Four pieces share one record that `convert_all` writes per adapter on every non-dry-run sync:

1. `convert_all` (`llmwiki/convert.py`) reclassifies "loaded but normalized to nothing" from a quiet `filtered` into `errored` + quarantine. The existing `run_outcomes.sync_failure` then puts it on the Home problems banner with no change there.
2. `convert_all` merges a per-adapter freshness record into the state at `sync.adapters`. The record is inlined into `llmwiki-state.js`, so Home renders freshness under each agent row of the Pipeline state table in the browser, with view-time ages, like the #374 banner.
3. `convert_all` survives an adapter whose store cannot be listed: it records the error on that adapter's record and goes on; `sync_failure` puts it on the Home banner.
4. `sync --status` (`llmwiki/sync/status.py`) prints the record plus a live pending count from a discovery pass.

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
| `label` | display label (`agent_label.adapter_label`), the key Home matches against Pipeline state rows |
| `error` | `"<ExcType>: <msg>"` (≤300 chars) when the store could not be listed this run; absent otherwise |
| `skipped` | `disabled` / `no_store` from `adapters.settings.skipped_sync_adapters`, written only by a full sync (no `--adapter`) for agent adapters it did not run |

- `convert_all` collects per-adapter values in memory and writes them through `save_sync_meta(…, adapters=…)`, which **merges** into `sync.adapters` (a `--adapter openclaw` run updates only openclaw). A run's record replaces the stored one except the carried-over keys, so a clean run drops a stale `error`. Written under `--force`, skipped under `--dry-run`.
- `state_store.default_state()` / `_ensure_shape` gain `sync.adapters: {}` (non-dict → `{}`).

### 2.3 Shared logic (`llmwiki/sync/freshness.py`, new)

- `AdapterFreshness` dataclass: name, verdict (`error` / `stale` / `pending` / `never` / `ok`, or `unknown` when pending cannot be computed), last_import, newest_source, pending, failed, lag_seconds.
- `classify(record, *, pending)`: `error` when the record has `error`; else `stale` when `failed > 0`; else `unknown` when pending is `None`; else `pending` when `pending > 0`; else `never` when no `last_import`; else `ok`. Lag = `newest_source − last_import` when stale/pending and both are known (`newest_source` alone when never imported).
- `count_pending(adapter_cls, config, files_state, record, now)`: discovery with the effective lookback (same `resolve_effective_since` + `discover_session_refs(since_dt=)` path as `convert_all`; extract a small shared helper in `convert.py` instead of duplicating), counting refs that are not stamped, are settled (older than `live_session_minutes`), and are newer than `last_checked`.
- `format_age(seconds)`: compact `5m` / `3h` / `2d` / `3w`. Used by the CLI only.

### 2.4 `sync --status` (`llmwiki/sync/status.py`)

After the counters table, add an `Agent imports:` table for `select_sync_adapters(config)`: agent, status (`ok` / `pending` / `STALE` / `ERROR` / `never`), last import, newest, pending, failed, lag. A live discovery error prints `unknown` for that row instead of failing the report. No paths are printed.

### 2.5 Home Pipeline state row (`llmwiki/render/js.py`, `llmwiki/render/css.py`)

- `renderStateWidget` appends `agentImportHtml(snapshot, row.label)` under the badge of each `kind === "session"` row. `agentImportLines(snapshot, label, nowMs)` reads the `sync.adapters` records whose `label` equals the row label: a muted `imported <age> ago` (latest `last_import`; no line without one); a red `error: can't read store` when any has `error`; else a red `stale · lag <duration>` when any has `failed > 0`. Ages use `formatRelativeAge(d, nowMs)` / `formatDuration`. A row without a matching record reads `no sync record yet` when other records exist, else nothing. A row whose records are all `skipped` appends `; disabled` (`disabled`) or `; no store` (`no_store`) to the import line (alone when there is no import time). Minutes / hours use short units (`min`, `hr(s)`) in these lines only. `last_import` is raised to the adapter's newest `sync.files` stamp when newer (`history_import`, consumed by `save_sync_meta`), so imports by older code or before upgrading still count. A family row (`Cursor`) with no exact record uses records labelled `Cursor …`. Failures go through `window.__llmwikiReportError`.
- Agents with no imported conversation have no row; the problems banner covers their failures.
- CSS: `.state-row-import` muted small text; `.state-row-import-bad` uses the danger colour.

### 2.6 Store listing errors (`llmwiki/convert.py`, `llmwiki/run_outcomes.py`)

- `convert_all` wraps adapter construction + `discover_lookback_refs` in `try/except Exception`: stderr `error: <name>: could not list sessions: <ExcType>: <msg>`, bump `errored`, write the record with `error`, continue with the next adapter.
- `sync_failure` counts an adapter whose record has a fresh `error` (`last_checked ≥ started_at`) as failed and adds `<name>: could not list sessions: <error>` to the detail.

### 2.7 Cursor IDE / Cursor CLI labels (`llmwiki/agent_label.py`)

- `_agent_map`: `cursor-ide`/`cursor_ide` → `Cursor IDE`, `cursor-cli`/`cursor_cli` → `Cursor CLI` (both `agent-cursor`); bare `cursor` stays `Cursor`.
- `detect_agent_label` checks `tags` for an exact adapter tag (`convert._adapter_tag` form) after `agent:` and before model / source / loose-tag heuristics, so a Cursor session on a Claude model reads as Cursor. Only raw transcripts (`sessionId` present) use this rule; a wiki page's default `claude-code` tag does not override its model.
- `adapter_label(name)` maps a registry name to the same label.

---

## 3. Impact and Risk Analysis

- **Behaviour change:** unreadable sources now count as sync errors → partial Sync outcome on Home, non-zero exit under `--fail-on-errors`. Intended; recorded in CHANGELOG.
- **False positives:** a legitimately empty non-zero-byte source would now be an error. Mitigated by keeping configured drop filters and zero-byte files quiet, and by the `BaseAdapter.holds_no_conversation(records)` hook (default `False`): `convert_all` asks it when records loaded but normalized to nothing, and `True` makes the source a quiet skip. OpenClaw returns `True` for a file with a `session` header and no message (an abandoned session). Known limitation: Gemini CLI and Copilot Chat read `*.json` sessions as JSONL, so a multi-line `*.json` session reads as unreadable — correct, since it is not imported. The probe found none on a real corpus.
- **Pending count (intended):** `count_pending` counts only sources newer than `last_checked`. A session live at the last sync and settled since is not counted; the next sync imports it.
- **Status latency:** the pending count re-runs discovery (no record loading). The status command only; Home and build are unaffected.
- **State size:** a few strings per adapter in a state that already inlines `sync.files`.
- **Label change:** Cursor sessions were one `Cursor` row (or `Claude` when a Claude model ran in Cursor); they now split into `Cursor IDE` / `Cursor CLI` across badges, analytics and the table after the next build.
- **Older writers:** `_ensure_shape` keeps unknown sync keys via `update`; a writer predating this change preserves `sync.adapters`.

---

## 4. Testing Strategy

- `convert_all` (extend the existing parse/R6 tests): a source whose normalize returns nothing → `errored` count, quarantine reason, no `sync.files` stamp, `sync_failure` names the adapter; drop-filter-only and zero-byte sources stay `filtered`; a later readable version clears quarantine and `failed`.
- `sync.adapters` record: written after sync, merged on `--adapter` runs, `last_import` carried over when nothing converted, absent under `--dry-run`.
- `sync --status` (extend `tests/cli/test_observability.py`): STALE row with lag; pending count for an unstamped settled newer source; ok after a clean adapter-only sync; no absolute paths in output.
- Home row line (extend the node-driven pattern of `tests/test_home_problems_banner.py`): imported / stale with lag / store error / no record.
- Store listing error: one adapter's discover raises → others convert, record has `error`, `sync_failure` names it; a clean run clears it. `sync --status` shows `ERROR`.
- Labels (extend `tests/test_state_widget.py`): adapter tags beat model heuristics; Cursor IDE / CLI split; `adapter_label` matches.
