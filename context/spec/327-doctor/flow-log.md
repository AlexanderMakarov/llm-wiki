# Flow log: 327-doctor

## fetch-ticket
- Issue: #110 — feat: `llmwiki doctor`
- Labels: enhancement, self-heal → `/implement-feature`
- Comment: provenance guided repair under doctor (#122)

## resume-detection
- Issue open; spec dir created as `327-doctor`

## workspace
- Branch: `feat/110-doctor`
- Worktree: `.claude/worktrees/feat-110-doctor`
- Throwaway vault: `.worktree-vault`

## specs
- `/awos:spec` amended to heal loop; functional **Approved**
- Locked: 1a consent; 2c all tiers runnable when confirmed; 3c default heal + `--check`/`--dry-run`; 4a exit codes secondary; 5a unknown = ticket+AI only
- Tech thickened: LLM spend policy; release-shipped JSON KB; ID-first matching + fingerprint/patterns/aliases + optional high-threshold lexical fallback (**no** doctor semantic/embedding engine); in-process then `sys.executable -m llmwiki`; **never sudo**
- Tech: `technical-considerations.md` (**Approved**); CONTRIBUTING TL;DR #14 + *CLI error strings and the doctor heal catalog*; agent pointers (not vault `AGENTS.md`)
- Amendment: KB is **current-package only** — no retired/deprecated museum; code↔`heal_kb.json` drift is a bug; delete removed failure entries
- `/awos:tasks` → `tasks.md` (7 slices; QA = testing-expert; Python = python-pro)
- Operator LGTM on tech/KB policy
- Specs committed (`docs: add spec for #110…`)
- `/awos:implement`: Slices 1–7 complete (acceptance suite by orchestrator after testing-expert limit)
- Smoke: operator confirmed UX good enough (incl. backlog_overdue semantics fix)
- Local review: `context/spec/327-doctor/review.md` — Request changes (2 Blockers, 5 Nits)
- Keep/drop: keep all; N5 = per-item confirms only (drop outer yes/no). Applied B1–B2, N1–N5
- Static gate: `ruff check` + `pytest tests/` green (after shell-completion docs + review fixes)
- Commit-push: issue link **`Closes #110`** — doctor heal loop delivers env+vault diagnose, fix catalog, consent runners, provenance heal path from the #110 comment; acceptance criteria owned by the issue are met (read-only-first-cut note superseded by locked heal-loop AWOS decisions)

## 2026-12-02 — /fix-bug #418 (doctor optional extras actionable)

### fetch-bug
- BUG_ID: 418
- Title: doctor treats missing optional [graph]/[add] extras as actionable failures
- Labels: bug, minor, self-heal
- URL: https://github.com/AlexanderMakarov/llm-wiki/issues/418
- Next: resume-detection

### resume-detection
- Issue OPEN; no merged fix PR for #418
- Owning SPEC_NAME: 327-doctor (existing doctor heal-loop spec)
- Next: workspace

### workspace
- BRANCH: fix/418-doctor-optional-extras
- WT: .claude/worktrees/fix-418-doctor-optional-extras
- TMP_VAULT: $WT/.worktree-vault
- MAIN: /home/USER/code/llm-wiki
- Next: diagnose

### diagnose
- Repro: `python3 -m llmwiki doctor --check --vault $TMP_VAULT` → exit 1; findings include `env.extra_add_missing`, `env.extra_graph_missing` (also `build.site_stale`, `synth.backend_dummy` on fresh vault)
- Root cause: `checks.py` `check_optional_extras` / `check_add_readiness` always emit; catalog `actionable: true`; `_exit_for_findings` → 1; no feature-in-use gate
- Proposed shape: emit-time non-actionable info unless opted in; keep catalog actionable for `--error`
- Next: classify

### classify
- Verdict: **Divergence** (lean-install exit-0 changes documented optional-extra heal posture in 327-doctor)
- SPEC_NAME: 327-doctor (amend in amend-spec)
- Awaiting operator choice on add/graph gating before fix stage
- Next: fix (after gating decision)

### classify (updated — operator 2026-12-02)
- Operator decision: exit codes follow **severity** (`error`/`warning` → exit 1; `info` → does not fail), **not** `actionable`.
- Optional extras are **info** (not warning/error); lean absence is legitimate.
- `actionable` remains the heal/suggest axis — doctor must still offer/run fixes for info findings (extras stay `actionable: true` + runners).
- Verdict remains **Divergence** vs R8 / area B posture in 327-doctor (amend in amend-spec).
- Next: fix

### fix
- Exit gate: `llmwiki/doctor/__init__.py` `_exit_for_findings` → severity (`error`/`warning` → 1); heal loop and `runnable_findings` still keyed on `actionable` + runner/tier
- Catalog: `llmwiki/doctor/heal_kb.json` `env.extra_graph_missing`, `env.extra_add_missing` → `severity: info` (actionable + runners unchanged); KB validation already allowed info+actionable
- Wording: `llmwiki/doctor/checks.py` privacy docstring, `llmwiki/cli.py` doctor help exit line
- Tests: `tests/test_doctor_skeleton.py`, `tests/test_doctor_checks.py`, `tests/test_doctor_kb_match.py`, `tests/test_doctor_acceptance.py`, `tests/test_doctor_lint_fold.py`; new tests fail with the code change reverted
- Side effect: `doctor --error` on a matched extra (markitdown paste) now exits 0 (info), was 1
- Docs: `docs/reference/cli.md` exit table, `CHANGELOG.md` existing Unreleased doctor bullet, `functional-spec.md` R8 + area B + Change Log
- Static gate: `ruff check` green; `pytest tests/test_doctor_*.py` green
- Next: full suite / commit-push

### verify-criteria (2026-12-02)
- Live vault `--check`: `env.extra_add_missing` / `env.extra_graph_missing` are `[info]` under “doctor can apply”; full exit 1 from unrelated error/warning findings only.
- Live `--check --error "No module named 'markitdown'"`: exit 0, runnable `install_extra:add`.
- Note: bare ImportError text for graphify does not catalog-match today (fingerprint strips quotes; add has bare `markitdown` pattern). Matching `env.extra_graph_missing` works. Out of #418 exit/severity scope; not blocking.
- Smoke: operator asked agent to self-check — confirmed proceed.
- Next: local-review

### local-review (2026-12-02)
- Review: context/spec/327-doctor/review.md — Verdict Comment; Blocker 0; Nit 3
- keep/drop: keep all (N1–N3)
- Applied: CHANGELOG/cli.md/spec Change Log note lint info no longer fails exit; test_doctor_ux warning fixture → synth.backend_dummy; lean-install test narrows severity assert to extras ids
- Next: commit-push

### commit-push (2026-12-02)
- Issue link keyword: Closes #418 (full delivery: severity-gated exit + extras as info + healable)
- Next: remote-gates (stop appending tracked flow-log after PR opens)
