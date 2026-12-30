"""Home pipeline State widget — estimate rows + dashboard mount."""

from __future__ import annotations

import json
from pathlib import Path

from llmwiki import build as build_mod
from llmwiki import raw_docs_site
from llmwiki.agent_label import adapter_label, detect_agent_label
from llmwiki.build import build_site, render_automation_details, render_automation_notice
from llmwiki.raw_docs_site import render_dashboard_body
from llmwiki.render import css, js
from llmwiki.state_store import (
    pipeline_on_disk_mismatch,
    pipeline_rows_missing_on_disk,
    read_state,
    synth_pipeline_shape_ok,
)
from llmwiki.synth.estimate import synthesize_estimate_report
from llmwiki.synth.pipeline import _discover_raw_sessions, refresh_synth_pending
from llmwiki.viz_wiki_value import render_home_metrics_strip


def test_dashboard_inlines_state_mount_not_old_cards():
    body = render_dashboard_body([], 0)
    assert 'id="llmwiki-state-widget"' in body
    assert "data-llmwiki-state-widget" in body
    assert body.index("Pipeline state") < body.index('id="llmwiki-state-widget"')
    assert "llmwiki-home-alerts" in body
    assert "llmwiki-problems" in body
    assert "llmwiki-home-ops-list" in body
    assert "llmwiki-home-collapsibles" in body
    assert "data-llmwiki-freshness" not in body
    assert "home-metrics-strip" not in body  # optional block from build
    assert "Pipeline state" in body
    assert "Recent raw documents" in body
    assert "automation-panel" not in body
    assert "queue-home-content" not in body
    assert "Sync, synthesis, and queue status at a glance" not in body
    assert "<summary><h3" not in body  # commands now live in the JS widget
    body_with_docs = render_dashboard_body(
        [
            raw_docs_site.DocEntry(
                title="T",
                url="documents/x.html",
                date="2026-01-01",
                source_label="doc",
                parts=1,
            )
        ],
        1,
    )
    assert "recent-doc-compact" in body_with_docs


def test_dashboard_home_section_order_and_automation_template(tmp_path: Path):
    """#321: Metrics before pipeline; automation details in collapsible template."""
    notice = render_automation_notice(tmp_path)
    assert "No automation configured" in notice
    assert "install-automation" in notice
    assert render_automation_details(tmp_path) == ""

    body = render_dashboard_body(
        [],
        0,
        automation_notice_html=notice,
        automation_details_html="<ul><li>Daily job</li></ul>",
        home_metrics_html=render_home_metrics_strip({}, wiki_page_count=0),
    )
    assert "see more on" in body
    assert body.index("Metrics") < body.index("Pipeline state")
    assert body.index("Pipeline state") < body.index('id="llmwiki-state-widget"')
    assert body.index("llmwiki-state-widget") < body.index("llmwiki-home-ops-list")
    assert body.index("llmwiki-home-ops-list") < body.index("Recent raw documents")
    assert body.index("Recent raw documents") < body.index("llmwiki-home-collapsibles")
    assert "automation-panel" not in body
    assert '<template id="llmwiki-automation-details">' in body


def test_dashboard_mount_includes_vault_root_attr(tmp_path: Path):
    body = render_dashboard_body([], 0, vault_root=tmp_path, repo_root=tmp_path / "repo")
    assert f'data-vault-root="{tmp_path}"' in body
    assert f'data-repo-root="{tmp_path / "repo"}"' in body


def test_state_widget_js_has_pipeline_table_and_collapsibles():
    assert "renderStateWidget" in js.JS
    assert "state-pipeline-table" in js.JS
    assert "renderProblemsBanner" in js.JS
    assert "llmwiki-problems" in js.JS
    assert "To synthesize" in js.JS
    assert "Eligible sources:" in js.JS or "state-table-overview" in js.JS
    assert "pipelineTableHeadHtml" in js.JS
    assert "wireGlobalFloatingHints" in js.JS
    assert "llmwiki-floating-hint-panel" in js.JS
    assert "tableColHint" not in js.JS
    assert "footCountCell" in js.JS
    assert "state-pipeline-ts-row" not in js.JS
    assert 'aria-label="Eligible sources"' in js.JS
    assert "Files layer:" not in js.JS
    assert 'aria-label="Files layer"' not in js.JS
    assert "<th>Queryable" in js.JS
    assert "<th>In site" in js.JS
    assert "On disk can exceed Raw" not in js.JS
    assert "sourcePagesNote" not in js.JS
    assert "Source pages (current state):" not in js.JS
    assert 'kind === "stubs"' in js.JS
    assert "totalOnDisk" in js.JS
    assert "home-knowledge-hint" not in js.JS  # knowledge moved to Wiki value metrics
    assert "state-knowledge-cards" not in js.JS
    assert "Candidates to review" in js.JS
    assert "home-candidates-line" in js.JS
    assert "Not synthesized sessions" in js.JS
    assert "Not synthesized docs" in js.JS
    assert "Estimate warnings" in js.JS
    assert "collapse-section" in js.JS
    assert "collapse-sections" in js.JS
    assert "collapse-section-count" in js.JS
    assert "data-llmwiki-state-widget" in js.JS
    assert "llmwiki sync --project" in js.JS
    assert "llmwiki synth" in js.JS
    assert "llmwiki synth --sources-only" in js.JS
    assert "llmwiki synth --candidates-only" in js.JS
    assert "llmwiki synth --estimate" in js.JS
    assert "llmwiki candidates list" in js.JS
    assert "llmwiki candidates promote --slug" in js.JS
    assert "escapeHtml(cmd)" in js.JS
    assert "code.textContent" in js.JS
    assert "Prefer the Command cell text" in js.JS
    assert "/wiki-candidates" in js.JS
    assert "data-repo-root" in js.JS
    assert "llmwiki checkout" in js.JS
    # One-shot agent launchers (prompt starts /wiki-candidates).
    assert 'agentReview("claude")' in js.JS
    assert 'agentReview("agent")' in js.JS
    assert 'agentReview("codex")' in js.JS
    # agy opens an interactive session from a prompt only with -i.
    assert 'agentReview("agy -i")' in js.JS
    assert "--commands-as-skills" in js.JS
    assert "' \"/wiki-candidates\"'" in js.JS or ' "/wiki-candidates"' in js.JS
    assert "Review/edit pending candidates" in js.JS
    assert "</span> sessions" in js.JS
    assert "state-source-docs" in js.JS
    # Vault is wrong cwd for slash commands — do not advertise opening agents there.
    assert "Open Claude Code in the vault" not in js.JS
    assert " && cursor ." not in js.JS
    assert 'detailsSection("Commands", 15,' in js.JS
    assert "queued " in js.JS
    assert "in progress " in js.JS
    # Stubs/Other disk-only rows use muted dashes; Knowledge layer stays numeric.
    assert 'var dash = \'<td class="muted">—</td>\';' in js.JS
    assert "diskOnly" in js.JS
    # Pipeline timeline list is rendered below metrics; collapsibles start with Automation.
    automation_idx = js.JS.index('detailsSection("Automation"')
    sessions_idx = js.JS.index('detailsSection("Not synthesized sessions"')
    assert automation_idx < sessions_idx
    assert "homeOpsListHtml" in js.JS
    assert "wireHomeOpsTimer" in js.JS
    assert 'detailsSection("Timeline"' not in js.JS
    assert "llmwiki-automation-details" in js.JS
    assert "renderProblemsBanner" in js.JS
    assert "problemEntries" in js.JS
    assert "ops.last_lint_error" in js.JS
    assert "Last lint:" not in js.JS
    assert "Last reflect run:" not in js.JS
    assert "Last lint run:" not in js.JS
    assert 'aria-label="Pipeline operations"' in js.JS
    assert "state-knowledge-table" not in js.JS
    assert "Unsynth estimate" not in js.JS
    assert "Queue task types" not in js.JS
    assert "Cost estimate" not in js.JS
    assert "previewLimit = 3" not in js.JS
    # Cost renders as ``42 ($1.2345)`` on one line, not ``$… → synth`` on a second.
    assert " → \" + escapeHtml(nextLabel" not in js.JS
    # Path-specific synthesize rows were replaced by the review-gate Commands set (#84).
    assert "llmwiki synthesize --path raw/sessions/" not in js.JS
    assert "llmwiki synthesize --path raw/docs/" not in js.JS
    # Prefer synth over the deprecated synthesize alias in Home Commands.
    assert "llmwiki synthesize --candidates-only" not in js.JS
    # Combined static blurb moved into per-table captions in JS.
    assert "Knowledge layer: To review → Entities / Concepts (vault-wide)." not in js.JS
    assert "vault-wide — not split by agent" not in js.JS


def test_state_widget_pipeline_stage_stamps_in_freshness_line():
    """#321: sync/synth/build stamps in table footer row; ops list for queue + estimate.

    # @layer: unit  # @spec: 321-home-pipeline-freshness
    """
    assert "homeOpsListHtml" in js.JS
    assert "formatAbsoluteLocal" in js.JS
    assert "ops.last_build_at" in js.JS
    assert "ops.last_synth_at" in js.JS
    assert "last_sync" in js.JS
    assert "60000" in js.JS  # relative-age refresh timer
    table_section = js.JS[js.JS.index("function renderStateWidget"): js.JS.index("function renderQueueTrace")]
    sync_idx = table_section.index("Last sync")
    synth_idx = table_section.index("Last synth")
    build_idx = table_section.index("Last build")
    assert sync_idx < synth_idx < build_idx
    ops_fn = js.JS[js.JS.index("function homeOpsListHtml"): js.JS.index("var _homeOpsTimer")]
    assert "candidatesReviewLineHtml" in js.JS
    assert 'href="candidates.html"' in js.JS
    assert "to_review_stale" in js.JS
    assert ops_fn.index("candidatesReviewLineHtml(") < ops_fn.index("Oldest pending")
    assert "Last lint" not in ops_fn
    assert "Last queue run" in ops_fn
    assert "Synth estimate updated" in ops_fn
    assert "Estimate updated" not in ops_fn
    assert 'detailsSection("Timeline"' not in js.JS


def test_state_widget_lint_errors_surface_in_problems_banner():
    """#374 / #256: lint errors become a Lint entry in the problems banner."""
    assert "ops.last_lint_error" in js.JS
    assert "function problemEntries" in js.JS
    assert "part: \"Lint\"" in js.JS
    assert "wiki checks found errors" in js.JS
    assert "m.test(lintError)" in js.JS
    assert 'detailsSection("Linter output"' in js.JS
    assert "var LINT_BANNER_MAX_LINES = 10;" not in js.JS
    assert "PROBLEM_DETAIL_MAX_LINES" in js.JS


def test_state_widget_linter_output_section_follows_estimate_warnings():
    """#256: full ``ops.last_lint_report`` in a collapsible right after Estimate warnings.

    # @layer: unit  # @spec: 234-home-timeline-automation-stamps
    """
    assert "ops.last_lint_report" in js.JS
    assert '<pre class="state-lint-report">' in js.JS
    assert "No linter output." in js.JS
    warnings_idx = js.JS.index('detailsSection("Estimate warnings"')
    report_idx = js.JS.index('detailsSection("Linter output", lintReportCount, lintReportBody)')
    assert warnings_idx < report_idx
    between = js.JS[warnings_idx:report_idx]
    assert between.count("detailsSection(") == 1
    assert ".state-lint-report" in css.CSS


def test_commands_table_offers_automation_before_the_manual_rows():
    """Home Commands leads with the daily job, and offers `all` as its manual equivalent."""
    install_idx = js.JS.index('commandRow("llmwiki install-automation"')
    all_idx = js.JS.index('commandRow("llmwiki all"')
    sync_idx = js.JS.index('commandRow("llmwiki sync"')
    assert install_idx < all_idx < sync_idx
    assert "the daily job" in js.JS
    assert "it can spend tokens" in js.JS
    # The estimate row is what the setup wizard points at for cost.
    assert "before the daily job first fires" in js.JS


def test_state_widget_js_on_disk_column_no_under_table_note():
    """#321: Queryable + In site columns; table before collapsibles on Home."""
    assert "<th>Queryable" in js.JS
    assert "<th>In site" in js.JS
    assert "sourcePagesNote" not in js.JS
    assert "Source pages (current state):" not in js.JS
    assert "buildCollapsiblesHtml" in js.JS
    assert "isHomeSplit" in js.JS
    assert "state-row-other" in js.JS
    assert "sumInSiteRows" in js.JS
    assert "siteHtmlCount - sumInSiteRows" in js.JS


def test_synth_pipeline_shape_ok():
    assert synth_pipeline_shape_ok({"pipeline": {"rows": []}})
    assert synth_pipeline_shape_ok({"pipeline": {"stages": ["raw"], "rows": [{"label": "Claude"}]}})
    assert not synth_pipeline_shape_ok({})
    assert not synth_pipeline_shape_ok({"pipeline": {}})
    assert not synth_pipeline_shape_ok({"pipeline": {"rows": "bad"}})
    assert not synth_pipeline_shape_ok({"pipeline": None})
    assert not synth_pipeline_shape_ok(None)


def test_pipeline_rows_missing_on_disk():
    """Pre-#81 rows lack on_disk; empty rows + pages on disk also need refresh."""
    assert not pipeline_rows_missing_on_disk({"pipeline": {"rows": []}})
    assert not pipeline_rows_missing_on_disk(
        {"pipeline": {"rows": [{"label": "Claude", "on_disk": 1}]}}
    )
    assert pipeline_rows_missing_on_disk(
        {"pipeline": {"rows": [{"label": "Claude", "raw": 1, "pending": 0, "synthesized": 0}]}}
    )
    assert pipeline_rows_missing_on_disk(
        {
            "pipeline": {"rows": []},
            "estimate": {"source_pages_on_disk": 3},
        }
    )
    assert not pipeline_rows_missing_on_disk(
        {
            "pipeline": {"rows": [{"label": "Stubs", "on_disk": 0}]},
            "estimate": {"source_pages_on_disk": 0},
        }
    )
    assert not pipeline_rows_missing_on_disk({})
    assert not pipeline_rows_missing_on_disk(None)


def test_pipeline_on_disk_mismatch(tmp_path: Path):
    """#145: stored on_disk totals vs wiki/sources file count (skip _context)."""
    wiki = tmp_path / "wiki"
    sources = wiki / "sources"
    sources.mkdir(parents=True)
    assert not pipeline_on_disk_mismatch(wiki, {"rows": []})
    assert not pipeline_on_disk_mismatch(
        wiki, {"rows": [{"label": "Claude", "on_disk": 0}]}
    )
    (sources / "a.md").write_text("# a\n", encoding="utf-8")
    (sources / "b.md").write_text("# b\n", encoding="utf-8")
    (sources / "c.md").write_text("# c\n", encoding="utf-8")
    (sources / "_context.md").write_text("# ctx\n", encoding="utf-8")
    assert pipeline_on_disk_mismatch(
        wiki, {"rows": [{"label": "Other", "on_disk": 0}]}
    )
    assert not pipeline_on_disk_mismatch(
        wiki, {"rows": [{"label": "Other", "on_disk": 3}]}
    )
    assert not pipeline_on_disk_mismatch(
        wiki,
        {
            "rows": [
                {"label": "Claude", "on_disk": 2},
                {"label": "Stubs", "on_disk": 1},
            ]
        },
    )
    assert pipeline_on_disk_mismatch(wiki, {"rows": "bad"}) is False
    assert pipeline_on_disk_mismatch(wiki, None) is False  # type: ignore[arg-type]


def test_estimate_pipeline_rows_by_agent(tmp_path: Path):

    raw = tmp_path / "raw" / "sessions"
    docs = tmp_path / "raw" / "docs"
    wiki = tmp_path / "wiki" / "sources"
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    wiki.mkdir(parents=True)

    (raw / "2026-07-01-claude.md").write_text(
        "---\ntitle: c\nproject: p\nagent: claude-code\n---\n\nhello claude\n",
        encoding="utf-8",
    )
    (raw / "2026-07-01-cursor.md").write_text(
        "---\ntitle: u\nproject: p\nagent: cursor\n---\n\nhello cursor\n",
        encoding="utf-8",
    )
    (docs / "note.md").write_text(
        "---\ntitle: Note\nproject: docs\n---\n\ndoc body\n",
        encoding="utf-8",
    )
    # On-disk wiki pages: synth-like frontmatter (no agent:) — join via source_file.
    (wiki / "claude-page.md").write_text(
        "---\ntitle: C\ntype: source\ntags: [claude-code, session-transcript]\n"
        "date: 2026-07-01\nsource_file: raw/sessions/2026-07-01-claude.md\n"
        "project: p\nmodel: claude-opus-4-20250514\nlast_updated: 2026-07-01\n"
        "---\n\n## Summary\n\nC.\n",
        encoding="utf-8",
    )
    (wiki / "doc-page.md").write_text(
        "---\ntitle: D\ntype: source\ntags: [raw-doc]\n---\n\n## Summary\n\nD.\n",
        encoding="utf-8",
    )
    (wiki / "stub-page.md").write_text(
        "---\ntitle: S\ntype: source\n"
        "source_file: raw/sessions/missing.md\n---\n\n"
        "<!-- llmwiki-pending: abc -->\n\n*Pending*\n",
        encoding="utf-8",
    )

    report = synthesize_estimate_report(
        raw_sessions=_discover_raw_sessions(raw),
        raw_root=raw,
        docs_root=docs,
        wiki_sources_dir=wiki,
        state_keys=set(),
        prefix_tokens=2000,
        include_subagents="all",
        exclude_headless=False,
    )
    labels = [r["label"] for r in report["pipeline_rows"]]
    assert "Claude" in labels
    assert "Cursor" in labels
    assert "Documents" in labels
    assert "Stubs" in labels
    assert report["pipeline_stages"] == ["raw", "synthesized"]
    by_label = {r["label"]: r for r in report["pipeline_rows"]}
    assert by_label["Claude"]["raw"] == 1
    assert by_label["Claude"]["pending"] == 1
    assert by_label["Claude"]["synthesized"] == 0
    assert by_label["Claude"]["next_usd"] > 0
    assert by_label["Claude"]["on_disk"] == 1
    assert by_label["Cursor"]["on_disk"] == 0
    assert by_label["Documents"]["raw"] == 1
    assert by_label["Documents"]["pending"] == 1
    assert by_label["Documents"]["on_disk"] == 1
    stubs_row = by_label["Stubs"]
    assert stubs_row["kind"] == "stubs"
    assert stubs_row["on_disk"] == 1
    assert stubs_row["raw"] == 0
    assert stubs_row["pending"] == 0
    assert stubs_row["synthesized"] == 0
    # File counts, not unique source_file keys.
    assert report["source_pages_on_disk"] == 3
    assert report["source_pages_sessions"] == 1
    assert report["source_pages_docs"] == 1
    assert report["source_page_stubs"] == 1
    agents = {it["agent"] for it in report["unsynth_items"]}
    assert "Claude" in agents
    assert "Cursor" in agents
    assert "Documents" in agents


def test_on_disk_joins_raw_agent_not_page_model(tmp_path: Path):
    """#81 C1: Cursor/OpenClaw page with Claude model must not mint a Claude on_disk row."""
    raw = tmp_path / "raw" / "sessions"
    wiki = tmp_path / "wiki" / "sources"
    raw.mkdir(parents=True)
    wiki.mkdir(parents=True)
    (tmp_path / "raw" / "docs").mkdir(parents=True)

    (raw / "2026-07-01-openclaw.md").write_text(
        "---\ntitle: o\nproject: p\nagent: openclaw\n"
        "model: claude-opus-4-20250514\n---\n\nhello openclaw\n",
        encoding="utf-8",
    )
    # Real synth frontmatter: model looks Claude-ish, no agent: on the page.
    (wiki / "openclaw-page.md").write_text(
        "---\ntitle: O\ntype: source\ntags: [openclaw, session-transcript]\n"
        "date: 2026-07-01\n"
        "source_file: raw/sessions/2026-07-01-openclaw.md\n"
        "project: p\nmodel: claude-opus-4-20250514\nlast_updated: 2026-07-01\n"
        "---\n\n## Summary\n\nJoined via raw agent.\n",
        encoding="utf-8",
    )

    report = synthesize_estimate_report(
        raw_sessions=_discover_raw_sessions(raw),
        raw_root=raw,
        docs_root=tmp_path / "raw" / "docs",
        wiki_sources_dir=wiki,
        state_keys=set(),
        prefix_tokens=2000,
        include_subagents="all",
        exclude_headless=False,
    )
    by_label = {r["label"]: r for r in report["pipeline_rows"]}
    assert "OpenClaw" in by_label
    assert by_label["OpenClaw"]["on_disk"] == 1
    assert by_label["OpenClaw"]["raw"] == 1
    assert "Claude" not in by_label
    assert "Stubs" not in by_label


def test_empty_vault_pipeline_has_no_zero_stubs_row(tmp_path: Path):
    """#81 N1: empty vault → rows=[] (no disk-only Stubs with on_disk=0)."""
    raw = tmp_path / "raw" / "sessions"
    docs = tmp_path / "raw" / "docs"
    wiki = tmp_path / "wiki" / "sources"
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    wiki.mkdir(parents=True)

    report = synthesize_estimate_report(
        raw_sessions=[],
        raw_root=raw,
        docs_root=docs,
        wiki_sources_dir=wiki,
        state_keys=set(),
        prefix_tokens=2000,
        include_subagents="all",
        exclude_headless=False,
    )
    assert report["pipeline_rows"] == []
    assert report["source_page_stubs"] == 0
    assert report["source_pages_on_disk"] == 0

def test_refresh_synth_pending_stores_pipeline(tmp_path: Path):
    vault = tmp_path / "vault"
    raw = vault / "raw" / "sessions"
    docs = vault / "raw" / "docs"
    wiki = vault / "wiki" / "sources"
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    wiki.mkdir(parents=True)
    (raw / "2026-07-01-openclaw.md").write_text(
        "---\ntitle: o\nproject: p\nagent: openclaw\n---\n\nhello openclaw\n",
        encoding="utf-8",
    )
    state_file = vault / "llmwiki-state.json"
    out = refresh_synth_pending(
        raw_dir=raw,
        docs_dir=docs,
        wiki_sources_dir=wiki,
        state_file=state_file,
        include_subagents="all",
        exclude_headless=False,
    )
    assert out["pending_total"] == 1
    assert out["pipeline"]["rows"]
    assert out["pipeline"]["rows"][0]["label"] == "OpenClaw"
    assert "to_review" in out["pipeline"]["stages"]
    assert out["pipeline"]["to_review"] == 0

    state = read_state(state_file)
    assert state["synth"]["pipeline"]["rows"][0]["label"] == "OpenClaw"
    assert state["synth"]["pending"][0]["agent"] == "OpenClaw"
    assert state["synth"]["pipeline"]["to_review"] == 0
    # #81: refresh writes current-state page/stub counts onto synth.estimate
    assert state["synth"]["estimate"]["source_pages_on_disk"] == 0
    assert state["synth"]["estimate"]["source_page_stubs"] == 0
    assert out["source_pages_on_disk"] == 0
    assert out["source_page_stubs"] == 0
    # No zero-count Stubs row — keeps Home onboarding hint for empty disk.
    assert all(r["label"] != "Stubs" for r in out["pipeline"]["rows"])


def test_refresh_synth_pending_stores_source_page_counts(tmp_path: Path):
    """#81: refresh recomputes on-disk page + stub counts into synth.estimate."""
    vault = tmp_path / "vault"
    raw = vault / "raw" / "sessions"
    docs = vault / "raw" / "docs"
    wiki = vault / "wiki" / "sources"
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    wiki.mkdir(parents=True)
    (wiki / "real.md").write_text(
        "---\ntitle: Real\ntype: source\n"
        "source_file: raw/sessions/a.md\n---\n\n## Summary\n\nReal.\n",
        encoding="utf-8",
    )
    (wiki / "stub.md").write_text(
        "---\ntitle: Stub\ntype: source\n"
        "source_file: raw/sessions/b.md\n---\n\n"
        "<!-- llmwiki-pending: abc -->\n\n*Pending*\n",
        encoding="utf-8",
    )
    state_file = vault / "llmwiki-state.json"
    out = refresh_synth_pending(
        raw_dir=raw,
        docs_dir=docs,
        wiki_sources_dir=wiki,
        state_file=state_file,
        include_subagents="all",
        exclude_headless=False,
    )
    assert out["source_pages_on_disk"] == 2
    assert out["source_page_stubs"] == 1
    state = read_state(state_file)
    est = state["synth"]["estimate"]
    assert est["source_pages_on_disk"] == 2
    assert est["source_page_stubs"] == 1
    # Home reads pipeline.rows[*].on_disk — not only estimate aggregates.
    rows = state["synth"]["pipeline"]["rows"]
    assert rows
    assert all("on_disk" in r for r in rows)
    by_label = {r["label"]: r for r in rows}
    assert by_label["Stubs"]["on_disk"] == 1
    # Session page with no joinable raw → Other (or agent if attributed).
    non_stub = [r for r in rows if r.get("kind") != "stubs"]
    assert sum(int(r["on_disk"]) for r in non_stub) == 1


def test_refresh_synth_pending_persists_pipeline_on_disk(tmp_path: Path):
    """#81: after refresh, each agent/docs pipeline row in state carries on_disk."""
    vault = tmp_path / "vault"
    raw = vault / "raw" / "sessions"
    docs = vault / "raw" / "docs"
    wiki = vault / "wiki" / "sources"
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    wiki.mkdir(parents=True)
    (raw / "2026-07-01-claude.md").write_text(
        "---\ntitle: c\nproject: p\nagent: claude-code\n---\n\nhello\n",
        encoding="utf-8",
    )
    (docs / "note.md").write_text("# Note\n\nbody\n", encoding="utf-8")
    (wiki / "claude-page.md").write_text(
        "---\ntitle: C\ntype: source\n"
        "source_file: raw/sessions/2026-07-01-claude.md\n"
        "project: p\n---\n\n## Summary\n\nClaude.\n",
        encoding="utf-8",
    )
    (wiki / "doc-page.md").write_text(
        "---\ntitle: D\ntype: source\n"
        "source_file: raw/docs/note.md\n---\n\n## Summary\n\nDoc.\n",
        encoding="utf-8",
    )
    state_file = vault / "llmwiki-state.json"
    refresh_synth_pending(
        raw_dir=raw,
        docs_dir=docs,
        wiki_sources_dir=wiki,
        state_file=state_file,
        include_subagents="all",
        exclude_headless=False,
    )
    rows = read_state(state_file)["synth"]["pipeline"]["rows"]
    by_label = {r["label"]: r for r in rows}
    assert by_label["Claude"]["on_disk"] == 1
    assert by_label["Documents"]["on_disk"] == 1
    assert all("on_disk" in r for r in rows)


def test_refresh_synth_pending_counts_candidates(tmp_path: Path):
    vault = tmp_path / "vault"
    raw = vault / "raw" / "sessions"
    docs = vault / "raw" / "docs"
    wiki = vault / "wiki"
    (wiki / "sources").mkdir(parents=True)
    cand = wiki / "candidates" / "entities"
    cand.mkdir(parents=True)
    (cand / "Foo.md").write_text(
        "---\ntitle: Foo\nstatus: candidate\nlast_updated: 2020-01-01\n---\n\n# Foo\n",
        encoding="utf-8",
    )
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    out = refresh_synth_pending(
        raw_dir=raw,
        docs_dir=docs,
        wiki_sources_dir=wiki / "sources",
        state_file=vault / "llmwiki-state.json",
        include_subagents="all",
        exclude_headless=False,
    )
    assert out["pipeline"]["to_review"] == 1
    assert out["pipeline"]["to_review_by_kind"]["entities"] == 1
    assert out["pipeline"]["to_review_stale"] == 1


# @spec: 387-pipeline-trusted-vs-topic-graph
def test_refresh_synth_pending_preserves_topic_metrics(tmp_path: Path):  # @regression
    """refresh_synth_pending preserves existing build-time topic_* counts on synth.pipeline."""
    vault = tmp_path / "vault"
    raw = vault / "raw" / "sessions"
    docs = vault / "raw" / "docs"
    wiki = vault / "wiki"
    (wiki / "sources").mkdir(parents=True)
    raw.mkdir(parents=True)
    docs.mkdir(parents=True)
    state_file = vault / "llmwiki-state.json"
    state_file.write_text(
        json.dumps(
            {
                "synth": {
                    "pipeline": {
                        "topic_entities": 5,
                        "topic_concepts": 3,
                        "topic_other": 2,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    out = refresh_synth_pending(
        raw_dir=raw,
        docs_dir=docs,
        wiki_sources_dir=wiki / "sources",
        state_file=state_file,
        include_subagents="all",
        exclude_headless=False,
    )
    assert out["pipeline"]["topic_entities"] == 5
    assert out["pipeline"]["topic_concepts"] == 3
    assert out["pipeline"]["topic_other"] == 2
    persisted = read_state(state_file)["synth"]["pipeline"]
    assert persisted["topic_entities"] == 5
    assert persisted["topic_concepts"] == 3
    assert persisted["topic_other"] == 2

def _seed_build_vault(tmp_path: Path) -> Path:
    """Minimal vault with one session so ``build_site`` has something to walk."""
    vault = tmp_path / "vault"
    raw = vault / "raw" / "sessions" / "demo"
    raw.mkdir(parents=True)
    (vault / "raw" / "docs").mkdir(parents=True)
    (vault / "wiki" / "sources").mkdir(parents=True)
    (raw / "2026-07-01T10-00-demo-x.md").write_text(
        '---\ntitle: "S"\ntype: source\nproject: demo\nagent: claude-code\n---\n# S\n',
        encoding="utf-8",
    )
    return vault


def test_build_backfills_missing_pipeline(tmp_path: Path, monkeypatch):
    """#70: v1.4-shaped state (no synth.pipeline) → first build writes rows."""

    vault = _seed_build_vault(tmp_path)
    # Pre-v1.5 state: pending/estimate present, pipeline absent.
    state_path = vault / "llmwiki-state.json"
    state_path.write_text(
        json.dumps(
            {
                "queue": {"items": [], "legacy_pending_paths": []},
                "sync": {"files": {}, "meta": {}, "counters": {}},
                "synth": {
                    "files": {},
                    "pending": [],
                    "pending_total": 0,
                    "pending_updated_at": "2026-07-01T00:00:00Z",
                    "estimate": {"updated_at": "2026-07-01T00:00:00Z"},
                },
                "quarantine": {"entries": []},
                "ops": {
                    "last_queue_run_at": "",
                    "last_lint_run_at": "",
                    "last_reflect_run_at": "",
                },
                "meta": {"schema_version": 1, "updated_at": "", "revision": 1},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert "pipeline" not in json.loads(state_path.read_text(encoding="utf-8"))["synth"]

    monkeypatch.setattr(build_mod, "REPO_ROOT", vault)
    monkeypatch.setattr(build_mod, "RAW_DIR", vault / "raw")
    monkeypatch.setattr(build_mod, "RAW_SESSIONS", vault / "raw" / "sessions")
    monkeypatch.setattr(build_mod, "DEFAULT_OUT_DIR", vault / "site")

    rc = build_site(
        out_dir=vault / "site",
        raw_sessions=vault / "raw" / "sessions",
        raw_dir=vault / "raw",
        wiki_dir=vault / "wiki",
    )
    assert rc == 0
    state = read_state(state_path)
    assert isinstance(state["synth"]["pipeline"]["rows"], list)
    assert state["synth"]["pipeline"]["rows"]
    # #81: build pipeline backfill also writes page/stub counts via refresh.
    assert "source_pages_on_disk" in state["synth"]["estimate"]
    assert "source_page_stubs" in state["synth"]["estimate"]
    sidecar = (vault / "llmwiki-state.js").read_text(encoding="utf-8")
    assert "pipeline" in sidecar
    assert "source_pages_on_disk" in sidecar

def test_build_skips_pipeline_refresh_when_shape_ok(tmp_path: Path, monkeypatch):
    """#70: once pipeline shape exists, build must not re-run the estimate walk."""

    vault = _seed_build_vault(tmp_path)
    state_path = vault / "llmwiki-state.json"
    refresh_synth_pending(
        raw_dir=vault / "raw" / "sessions",
        docs_dir=vault / "raw" / "docs",
        wiki_sources_dir=vault / "wiki" / "sources",
        state_file=state_path,
        include_subagents="all",
        exclude_headless=False,
    )
    calls: list[object] = []

    def _spy(**kwargs):
        calls.append(kwargs)
        raise AssertionError("refresh_synth_pending must not run when shape is ok")

    monkeypatch.setattr(build_mod, "REPO_ROOT", vault)
    monkeypatch.setattr(build_mod, "RAW_DIR", vault / "raw")
    monkeypatch.setattr(build_mod, "RAW_SESSIONS", vault / "raw" / "sessions")
    monkeypatch.setattr(build_mod, "DEFAULT_OUT_DIR", vault / "site")
    monkeypatch.setattr(
        "llmwiki.synth.pipeline.refresh_synth_pending",
        _spy,
    )

    rc = build_site(
        out_dir=vault / "site",
        raw_sessions=vault / "raw" / "sessions",
        raw_dir=vault / "raw",
        wiki_dir=vault / "wiki",
    )
    assert rc == 0
    assert calls == []


def test_build_backfills_pipeline_rows_missing_on_disk(tmp_path: Path, monkeypatch):
    """#81: pre-on_disk pipeline rows look shape-ok but Home would show 0 — build refreshes."""

    vault = _seed_build_vault(tmp_path)
    wiki = vault / "wiki" / "sources"
    (wiki / "claude-page.md").write_text(
        "---\ntitle: C\ntype: source\n"
        "source_file: raw/sessions/demo/2026-07-01T10-00-demo-x.md\n"
        "project: demo\n---\n\n## Summary\n\nSeeded.\n",
        encoding="utf-8",
    )
    state_path = vault / "llmwiki-state.json"
    # Shape-ok pre-#81 snapshot: raw/pending/synthesized present, on_disk absent.
    state_path.write_text(
        json.dumps(
            {
                "queue": {"items": [], "legacy_pending_paths": []},
                "sync": {"files": {}, "meta": {}, "counters": {}},
                "synth": {
                    "files": {},
                    "pending": [],
                    "pending_total": 0,
                    "pending_updated_at": "2026-07-01T00:00:00Z",
                    "estimate": {
                        "updated_at": "2026-07-01T00:00:00Z",
                        "source_pages_on_disk": 1,
                    },
                    "pipeline": {
                        "stages": ["raw", "synthesized"],
                        "rows": [
                            {
                                "id": "claude",
                                "label": "Claude",
                                "kind": "session",
                                "raw": 1,
                                "pending": 1,
                                "synthesized": 0,
                                "next_usd": 0.0,
                            }
                        ],
                        "updated_at": "2026-07-01T00:00:00Z",
                    },
                },
                "quarantine": {"entries": []},
                "ops": {
                    "last_queue_run_at": "",
                    "last_lint_run_at": "",
                    "last_reflect_run_at": "",
                },
                "meta": {"schema_version": 1, "updated_at": "", "revision": 1},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    seeded = json.loads(state_path.read_text(encoding="utf-8"))
    assert "on_disk" not in seeded["synth"]["pipeline"]["rows"][0]
    assert synth_pipeline_shape_ok(seeded["synth"])
    assert pipeline_rows_missing_on_disk(seeded["synth"])

    monkeypatch.setattr(build_mod, "REPO_ROOT", vault)
    monkeypatch.setattr(build_mod, "RAW_DIR", vault / "raw")
    monkeypatch.setattr(build_mod, "RAW_SESSIONS", vault / "raw" / "sessions")
    monkeypatch.setattr(build_mod, "DEFAULT_OUT_DIR", vault / "site")

    rc = build_site(
        out_dir=vault / "site",
        raw_sessions=vault / "raw" / "sessions",
        raw_dir=vault / "raw",
        wiki_dir=vault / "wiki",
    )
    assert rc == 0
    state = read_state(state_path)
    rows = state["synth"]["pipeline"]["rows"]
    assert rows
    assert all("on_disk" in r for r in rows)
    by_label = {r["label"]: r for r in rows}
    assert by_label["Claude"]["on_disk"] == 1
    assert not pipeline_rows_missing_on_disk(state["synth"])


def test_build_refreshes_pipeline_on_disk_mismatch(tmp_path: Path, monkeypatch):
    """#145: shape-ok snapshot with on_disk:0 but files on disk → rebuild counts."""

    vault = _seed_build_vault(tmp_path)
    wiki = vault / "wiki" / "sources"
    for name in ("one.md", "two.md", "three.md"):
        (wiki / name).write_text(
            f"---\ntitle: {name}\ntype: source\nproject: demo\n---\n\n## Summary\n\nSeeded.\n",
            encoding="utf-8",
        )
    (wiki / "_context.md").write_text("# folder context\n", encoding="utf-8")
    state_path = vault / "llmwiki-state.json"
    # Shape-ok with on_disk present but wrong (0 vs 3 real pages).
    state_path.write_text(
        json.dumps(
            {
                "queue": {"items": [], "legacy_pending_paths": []},
                "sync": {"files": {}, "meta": {}, "counters": {}},
                "synth": {
                    "files": {},
                    "pending": [],
                    "pending_total": 0,
                    "pending_updated_at": "2026-07-01T00:00:00Z",
                    "estimate": {
                        "updated_at": "2026-07-01T00:00:00Z",
                        "source_pages_on_disk": 0,
                    },
                    "pipeline": {
                        "stages": ["raw", "synthesized"],
                        "rows": [
                            {
                                "id": "other",
                                "label": "Other",
                                "kind": "other",
                                "raw": 0,
                                "pending": 0,
                                "synthesized": 0,
                                "on_disk": 0,
                                "next_usd": 0.0,
                            }
                        ],
                        "updated_at": "2026-07-01T00:00:00Z",
                    },
                },
                "quarantine": {"entries": []},
                "ops": {
                    "last_queue_run_at": "",
                    "last_lint_run_at": "",
                    "last_reflect_run_at": "",
                },
                "meta": {"schema_version": 1, "updated_at": "", "revision": 1},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    seeded = json.loads(state_path.read_text(encoding="utf-8"))
    assert synth_pipeline_shape_ok(seeded["synth"])
    assert not pipeline_rows_missing_on_disk(seeded["synth"])
    assert pipeline_on_disk_mismatch(
        vault / "wiki", seeded["synth"]["pipeline"]
    )

    monkeypatch.setattr(build_mod, "REPO_ROOT", vault)
    monkeypatch.setattr(build_mod, "RAW_DIR", vault / "raw")
    monkeypatch.setattr(build_mod, "RAW_SESSIONS", vault / "raw" / "sessions")
    monkeypatch.setattr(build_mod, "DEFAULT_OUT_DIR", vault / "site")

    rc = build_site(
        out_dir=vault / "site",
        raw_sessions=vault / "raw" / "sessions",
        raw_dir=vault / "raw",
        wiki_dir=vault / "wiki",
    )
    assert rc == 0
    state = read_state(state_path)
    rows = state["synth"]["pipeline"]["rows"]
    assert sum(int(r.get("on_disk") or 0) for r in rows) == 3
    assert state["synth"]["estimate"]["source_pages_on_disk"] == 3
    assert not pipeline_on_disk_mismatch(vault / "wiki", state["synth"]["pipeline"])


def test_build_skips_pipeline_refresh_when_on_disk_matches(
    tmp_path: Path, monkeypatch
):
    """#145: matching on_disk totals → build must not re-run estimate."""

    vault = _seed_build_vault(tmp_path)
    wiki = vault / "wiki" / "sources"
    (wiki / "page.md").write_text(
        "---\ntitle: P\ntype: source\n"
        "source_file: raw/sessions/demo/2026-07-01T10-00-demo-x.md\n"
        "project: demo\n---\n\n## Summary\n\nSeeded.\n",
        encoding="utf-8",
    )
    state_path = vault / "llmwiki-state.json"
    refresh_synth_pending(
        raw_dir=vault / "raw" / "sessions",
        docs_dir=vault / "raw" / "docs",
        wiki_sources_dir=wiki,
        state_file=state_path,
        include_subagents="all",
        exclude_headless=False,
    )
    before_state = json.loads(state_path.read_text(encoding="utf-8"))
    before_pipeline = before_state["synth"]["pipeline"]
    before_on_disk = sum(int(r.get("on_disk") or 0) for r in before_pipeline["rows"])
    assert before_on_disk >= 1
    assert not pipeline_on_disk_mismatch(vault / "wiki", before_pipeline)
    calls: list[object] = []

    def _spy(**kwargs):
        calls.append(kwargs)
        raise AssertionError("refresh_synth_pending must not run when on_disk matches")

    monkeypatch.setattr(build_mod, "REPO_ROOT", vault)
    monkeypatch.setattr(build_mod, "RAW_DIR", vault / "raw")
    monkeypatch.setattr(build_mod, "RAW_SESSIONS", vault / "raw" / "sessions")
    monkeypatch.setattr(build_mod, "DEFAULT_OUT_DIR", vault / "site")
    monkeypatch.setattr(build_mod, "refresh_synth_pending", _spy)

    rc = build_site(
        out_dir=vault / "site",
        raw_sessions=vault / "raw" / "sessions",
        raw_dir=vault / "raw",
        wiki_dir=vault / "wiki",
    )
    assert rc == 0
    assert calls == []
    after = json.loads(state_path.read_text(encoding="utf-8"))
    # Candidate-review may rewrite state meta; pipeline on_disk snapshot stays put.
    assert after["synth"]["pipeline"]["rows"] == before_pipeline["rows"]
    assert after["synth"]["pipeline"]["updated_at"] == before_pipeline["updated_at"]
    assert sum(int(r.get("on_disk") or 0) for r in after["synth"]["pipeline"]["rows"]) == (
        before_on_disk
    )


# ─── Cursor IDE / Cursor CLI are separate agents ──────────────────────────


def test_adapter_tag_names_the_agent_before_model_heuristics():
    """A Cursor session running a Claude model still reads as its Cursor surface."""
    ide = {"sessionId": "s-1", "tags": ["cursor-ide", "session-transcript"], "model": "claude-sonnet-4-5",
           "source_file": "raw/sessions/2026-07-01-cursor-x.md"}
    cli = {"sessionId": "s-2", "tags": ["cursor-cli", "session-transcript"], "model": ""}
    assert detect_agent_label(ide) == ("Cursor IDE", "agent-cursor")
    assert detect_agent_label(cli) == ("Cursor CLI", "agent-cursor")
    assert detect_agent_label({"agent": "cursor"}) == ("Cursor", "agent-cursor")
    assert detect_agent_label({"tags": ["cursor", "notes"]}) == ("Cursor", "agent-cursor")


def test_wiki_page_default_tag_does_not_override_its_model():
    """Only a raw transcript's tag names its adapter; a wiki page's default ``claude-code`` tag does not."""
    page = {"type": "source", "tags": ["claude-code", "session-transcript"], "model": "gpt-5"}
    assert detect_agent_label(page) == ("Codex", "agent-codex")
    assert detect_agent_label({**page, "sessionId": "s-3"}) == ("Claude", "agent-claude")


def test_adapter_label_matches_session_labels():
    assert adapter_label("cursor_ide") == ("Cursor IDE", "agent-cursor")
    assert adapter_label("cursor_cli") == ("Cursor CLI", "agent-cursor")
    assert adapter_label("claude_code") == detect_agent_label({"tags": ["claude-code"]})
    assert adapter_label("codex_cli") == ("Codex", "agent-codex")
