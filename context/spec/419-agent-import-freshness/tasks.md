# Tasks: Per-agent import freshness (#422)

Spec: `context/spec/419-agent-import-freshness/` (functional + technical Approved).

- [ ] **Slice 1: Unreadable sources become import errors**
  - [ ] Split the empty-records check in `convert_all`: normalize-empty from a non-empty load (or a non-zero-byte file) → `errored` + quarantine `UNREADABLE_REASON`, no `sync.files` stamp; drop-filter-empty and zero-byte stay `filtered`. **[Agent: python-pro]**
  - [ ] Tests: errored count, quarantine reason, no stamp, `sync_failure` names the adapter; drop-filter and zero-byte stay quiet; readable replacement clears quarantine. **[Agent: python-pro]**
  - [ ] Verify: ruff + pytest on touched tests. **[Agent: general-purpose]**

- [ ] **Slice 2: Per-adapter `sync.adapters` record + `sync --status` section**
  - [ ] `state_store` shape `sync.adapters`; `save_sync_meta(…, adapters=)` merge; `convert_all` collects `last_checked` / `last_import` (carried over) / `newest_source` / `candidates` / `failed`. **[Agent: python-pro]**
  - [ ] New `llmwiki/sync/freshness.py` (classify, count_pending via shared discovery helper, format_age); `sync --status` "Agent imports" table. **[Agent: python-pro]**
  - [ ] Tests: record written/merged/carried over/absent under dry-run; status STALE + lag, pending count, ok after adapter-only sync, no absolute paths. **[Agent: python-pro]**
  - [ ] Verify: ruff + pytest; `python3 -m llmwiki sync --status --vault "$TMP_VAULT"`. **[Agent: general-purpose]**

- [ ] **Slice 3: Home "Agent imports" strip**
  - [ ] Mount in `render_dashboard_body`; JS `agentImportChips` / `renderAgentImports` from `snapshot.sync.adapters` (view-time ages, hidden when empty, errors reported); CSS chips. **[Agent: python-pro]**
  - [ ] Tests: node-driven chips + stale text + hidden-when-empty; mount present in dashboard HTML. **[Agent: python-pro]**
  - [ ] Verify: build `$TMP_VAULT` and open Home with Playwright. **[Agent: general-purpose]**

- [ ] **Slice 4: Docs + CHANGELOG**
  - [ ] `docs/reference/cli.md` (sync --status section), `docs/reference/state-persistence.md` (`sync.adapters`), `docs/reference/ui.md` (Home strip), CHANGELOG `[Unreleased]` Added + Changed (unreadable → error). **[Agent: general-purpose]**
