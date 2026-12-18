# Tasks: Per-agent import freshness (#422)

Spec: `context/spec/419-agent-import-freshness/` (functional + technical Approved).

- [x] **Slice 1: Unreadable sources become import errors**
  - [x] Split the empty-records check in `convert_all`: normalize-empty from a non-empty load (or a non-zero-byte file) → `errored` + quarantine `UNREADABLE_REASON`, no `sync.files` stamp; drop-filter-empty and zero-byte stay `filtered`. **[Agent: python-pro]**
  - [x] Tests: errored count, quarantine reason, no stamp, `sync_failure` names the adapter; drop-filter and zero-byte stay quiet; readable replacement clears quarantine. **[Agent: python-pro]**
  - [x] Verify: ruff + pytest on touched tests. **[Agent: general-purpose]**

- [x] **Slice 2: Per-adapter `sync.adapters` record + `sync --status` section**
  - [x] `state_store` shape `sync.adapters`; `save_sync_meta(…, adapters=)` merge; `convert_all` collects `last_checked` / `last_import` (carried over) / `newest_source` / `candidates` / `failed`. **[Agent: python-pro]**
  - [x] New `llmwiki/sync/freshness.py` (classify, count_pending via shared discovery helper, format_age); `sync --status` "Agent imports" table. **[Agent: python-pro]**
  - [x] Tests: record written/merged/carried over/absent under dry-run; status STALE + lag, pending count, ok after adapter-only sync, no absolute paths. **[Agent: python-pro]**
  - [x] Verify: ruff + pytest; `python3 -m llmwiki sync --status --vault "$TMP_VAULT"`. **[Agent: general-purpose]**

- [x] **Slice 3: Home "Agent imports" strip** (replaced in Slice 5)
  - [x] Mount in `render_dashboard_body`; JS `agentImportChips` / `renderAgentImports` from `snapshot.sync.adapters` (view-time ages, hidden when empty, errors reported); CSS chips. **[Agent: python-pro]**
  - [x] Tests: node-driven chips + stale text + hidden-when-empty; mount present in dashboard HTML. **[Agent: python-pro]**
  - [x] Verify: build `$TMP_VAULT` and open Home with Playwright. **[Agent: general-purpose]**

- [x] **Slice 4: Docs + CHANGELOG**
  - [x] `docs/reference/cli.md` (sync --status section), `docs/reference/state-persistence.md` (`sync.adapters`), `docs/reference/ui.md` (Home strip), CHANGELOG `[Unreleased]` Added + Changed (unreadable → error). **[Agent: general-purpose]**

- [x] **Slice 5: Rework after smoke**
  - [x] Replace the Home strip with a freshness line under each agent row of the Pipeline state table (`label` on `sync.adapters` records; `agentImportLines` / `agentImportHtml`); remove the strip mount, JS, CSS and tests. **[Agent: python-pro]**
  - [x] Split Cursor into `Cursor IDE` / `Cursor CLI` labels; adapter tags beat model heuristics; `adapter_label` helper. **[Agent: python-pro]**
  - [x] Store listing errors: `convert_all` records `error` and continues; `sync_failure` names the adapter; `sync --status` shows `ERROR`; row reads `error: can't read store`. **[Agent: python-pro]**
  - [x] Tests, spec, docs and CHANGELOG updated; ruff + pytest; smoke `sync --status` + `build`. **[Agent: python-pro]**

- [x] **Slice 6: Local review follow-ups (keep N2–N4; N1 documented as intended)**
  - [x] N2: `BaseAdapter.holds_no_conversation(records)` hook; `convert_all` treats a recognised empty session as a quiet skip; OpenClaw implements it for header-only sessions; Gemini JSON limitation documented. **[Agent: orchestrator]**
  - [x] N3: adapter-tag-first labelling only for raw transcripts (`sessionId`); test pins wiki-page vs raw behaviour. **[Agent: orchestrator]**
  - [x] N4: CHANGELOG names the dropped `llmwiki.sync` re-exports; `llmwiki/sync/freshness.py` staged at commit. **[Agent: orchestrator]**
  - [x] N1: pending-count gap documented as intended (spec, tech, cli.md). **[Agent: orchestrator]**
