import html as html_lib
import re
from datetime import datetime
from html import escape
from pathlib import Path

import pytest

from llmwiki import REPO_ROOT
from llmwiki import build as build_mod
from llmwiki.build import build_site, render_analytics
from llmwiki.session_tokens_usage import upsert_session_tokens
from llmwiki.state_store import read_state
from llmwiki.viz_wiki_value import (
    render_candidates_review_section,
    render_home_metrics_strip,
    render_mcp_heaviest_card,
    render_mcp_usage_section,
    render_project_usage_block,
    render_wiki_value_section,
)


def test_mcp_section_renders_tools_and_totals_caption():
    totals = {
        "total_calls": 12, "total_items_returned": 40, "total_server_processes": 3,
        "per_tool": {
            "wiki_search": {"calls": 8, "zero_hits": 2, "zero_hit_rate": 0.25, "resp_bytes": 0, "items_returned": 30},
            "wiki_health":   {"calls": 4, "zero_hits": 0, "zero_hit_rate": 0.0,  "resp_bytes": 0, "items_returned": 0},
        },
        "per_project": {"proj-x": {"calls": 12, "resp_bytes": 0, "items_returned": 40, "server_processes": 3}},
    }
    html_out = render_mcp_usage_section(totals, {"proj-x": 5}, link_prefix="")
    assert "wiki_search" in html_out
    assert "mcp-usage-table" in html_out             # per-tool table present
    assert "12 MCP calls" in html_out                # totals caption
    assert "40 items returned" in html_out
    assert "3 server processes" in html_out
    assert "5 raw documents" in html_out
    # the most-active project moved out of this section into its own card
    assert "Most MCP-active project" not in html_out


def test_mcp_section_empty_without_data():
    empty = {"total_calls": 0, "total_items_returned": 0, "total_server_processes": 0,
             "per_tool": {}, "per_project": {}}
    assert render_mcp_usage_section(empty, {}, link_prefix="") == ""


def test_mcp_heaviest_card_picks_top_project():
    totals = {"per_project": {
        "proj-a": {"calls": 3}, "proj-b": {"calls": 9}, "proj-c": {"calls": 1},
    }}
    card = render_mcp_heaviest_card(totals, link_prefix="")
    assert "Heaviest project by MCP usage" in card
    assert "proj-b" in card and ">9<" in card
    assert 'href="projects/proj-b.html"' in card


def test_mcp_heaviest_card_ignores_unattributed_calls():
    """#51: the unattributed bucket is not a project — surfacing it would both
    name a project that never called and link to a page that doesn't exist."""
    totals = {"per_project": {
        "unknown": {"calls": 42}, "proj-a": {"calls": 3},
    }}
    card = render_mcp_heaviest_card(totals, link_prefix="")
    assert "proj-a" in card and ">3<" in card
    assert "unknown" not in card


def test_mcp_heaviest_card_empty_when_every_call_is_unattributed():
    assert render_mcp_heaviest_card(
        {"per_project": {"unknown": {"calls": 42}}}, link_prefix="") == ""


def test_mcp_heaviest_card_empty_without_telemetry():
    assert render_mcp_heaviest_card({"per_project": {}}, link_prefix="") == ""
    assert render_mcp_heaviest_card({"per_project": {"p": {"calls": 0}}}, link_prefix="") == ""


def test_project_usage_block_shows_project_slice():
    totals = {"per_project": {"proj-x": {"calls": 7, "items_returned": 20, "server_processes": 2, "resp_bytes": 0}},
              "per_tool": {}}
    out = render_project_usage_block("proj-x", totals, doc_count=4)
    # anchor on the value cells so a wrong number can't pass on an incidental
    # substring match (e.g. "2" inside a class name)
    assert ">7</div>" in out       # MCP calls
    assert ">20</div>" in out      # items returned
    assert ">2</div>" in out       # server processes
    assert ">4</div>" in out       # raw documents
    assert "MCP server processes" in out


def test_project_usage_block_empty_without_data():
    totals = {"per_project": {}, "per_tool": {}}
    assert render_project_usage_block("proj-x", totals, doc_count=0) == ""


def test_project_usage_block_renders_per_tool_table():
    totals = {
        "per_project": {"proj-x": {"calls": 3, "items_returned": 7, "server_processes": 1, "resp_bytes": 0}},
        "per_project_tool": {"proj-x": {
            "wiki_search": {"calls": 2, "items_returned": 7},
            "wiki_health":   {"calls": 1, "items_returned": 0},
        }},
        "per_tool": {},
    }
    out = render_project_usage_block("proj-x", totals, doc_count=0)
    assert "wiki_search" in out and "wiki_health" in out
    assert "mcp-usage-table" in out          # per-tool table present
    assert "—" in out                        # wiki_health (non-entity) items cell is em dash


def test_wiki_value_section_renders_cards_without_chart():
    totals = {
        "total_calls": 10,
        "per_tool": {
            "wiki_search": {"calls": 7, "zero_hits": 1},
            "wiki_add": {"calls": 2, "zero_hits": 0},
            "wiki_health": {"calls": 1, "zero_hits": 0},
        },
        "per_project": {
            "unknown": {"calls": 5},
            "proj-a": {"calls": 5},
        },
    }
    out = render_wiki_value_section(
        totals,
        mcp_days={
            "2026-07-18": {"mcp_calls": 2},
            "2026-07-19": {"mcp_calls": 8},
        },
        session_days={"2026-07-18": 1, "2026-07-19": 3},
        corpus_mix={"session": 10, "doc": 4, "other": 0, "total": 14},
        read_mix={"session": 3, "doc": 1, "other": 0, "total": 4},
        top_pages=[("wiki/sources/a.md", 5)],
        dead_stock=["wiki/sources/dead.md"],
        dead_stock_total=1,
        wiki_page_count=14,
        docs_by_project={"proj-a": 2},
    )
    assert "Wiki usage" not in out or "LLM-Wiki MCP usage" in out
    assert "LLM-Wiki MCP usage" in out
    assert "Wiki value" not in out
    assert "Retrievals" in out
    assert ">7</div>" in out
    assert "Distinct projects" in out
    assert ">1</div>" in out  # attributed project count
    assert "unattributed calls" in out
    assert "wiki-value-chart" not in out
    assert "wiki-value-bar" not in out
    assert "Corpus: 10 session pages · 4 doc pages" in out
    assert "Top-earning pages" in out
    assert "wiki/sources/a.md" in out
    assert "Dead stock" in out
    assert "collapse-section" in out
    assert "collapse-section-count" in out
    assert "wiki/sources/dead.md" in out
    assert "<h3>Dead stock" not in out
    assert "10 MCP calls" in out
    assert "mcp-usage-table" in out


@pytest.mark.parametrize(("followup", "value", "sub"), [
    ({"searches": 4, "opened": 1}, "25%", "1 of 4 searches"),
    ({"searches": 1, "opened": 0}, "0%", "0 of 1 search"),
    ({"searches": 0, "opened": 0}, "—", "no searches recorded yet"),
    (None, "—", "no searches recorded yet"),
])
def test_searches_opened_card(followup, value, sub):
    """The card gives the share of searches that led to an opened page, and
    says so when no search was recorded, as with totals older than the count."""
    totals = {"total_calls": 9, "per_tool": {}, "per_project": {}}
    if followup is not None:
        totals["search_followup"] = followup
    out = render_wiki_value_section(totals)
    card = out.split("Searches opened</div>")[1].split("</div></div>")[0]
    assert f'token-stat-value">{value}</div>' in card
    assert card.endswith(f">{sub}")


def test_wiki_value_section_empty_without_data():
    assert render_wiki_value_section(
        {"total_calls": 0, "per_tool": {}, "per_project": {}},
    ) == ""


def test_wiki_value_excludes_unknown_from_distinct_projects():
    totals = {
        "total_calls": 3,
        "per_tool": {"wiki_search": {"calls": 3, "zero_hits": 0}},
        "per_project": {"unknown": {"calls": 3}},
    }
    out = render_wiki_value_section(totals, wiki_page_count=1)
    assert "Distinct projects" in out
    assert ">0</div>" in out
    assert "3 unattributed calls" in out


def _analytics_session(
    date: str, project: str = "demo", *, with_tokens: bool = False,
) -> tuple:
    meta = {
        "title": f"session-{date}",
        "slug": f"session-{date}",
        "project": project,
        "date": date,
        "model": "claude-sonnet-4-6",
        "tools_used": [],
    }
    if with_tokens:
        meta["token_totals"] = {
            "input": 1000,
            "output": 500,
            "cache_read": 2000,
            "cache_creation": 100,
        }
    return (Path(f"raw/sessions/{date}-{project}.md"), meta, "body")


def _render_analytics(tmp_path: Path, **kwargs) -> str:
    groups = kwargs.pop("groups", {"demo": [_analytics_session("2026-07-20")]})
    all_sources = kwargs.pop(
        "all_sources", [s for sessions in groups.values() for s in sessions],
    )
    out_path = render_analytics(
        groups=groups,
        all_sources=all_sources,
        out_dir=tmp_path,
        **kwargs,
    )
    return out_path.read_text(encoding="utf-8")


def test_analytics_section_order_activity_recent_projects_wiki_usage(tmp_path: Path):
    wiki_dir = tmp_path / "wiki"
    wiki_dir.mkdir()
    (wiki_dir / "log.md").write_text(
        "## [2026-07-20] ingest | demo source\n- Processed: 1\n",
        encoding="utf-8",
    )
    groups = {"demo": [_analytics_session("2026-07-20", with_tokens=True)]}
    html_out = _render_analytics(
        tmp_path,
        groups=groups,
        wiki_dir=wiki_dir,
        usage_totals={
            "total_calls": 5,
            "total_items_returned": 10,
            "total_server_processes": 1,
            "per_tool": {"wiki_search": {"calls": 5, "items_returned": 10, "zero_hit_rate": 0.0}},
            "per_project": {"demo": {"calls": 5}},
        },
        wiki_value={
            "mcp_days": {"2026-07-19": {"mcp_calls": 3}},
            "wiki_page_count": 1,
        },
    )
    pos_token = html_out.index("primary-metrics-section")
    pos_secondary = html_out.index("secondary-metrics-section")
    pos_activity = html_out.index('<h2>Activity</h2>')
    pos_recent = html_out.index("recently-updated-section")
    pos_projects = html_out.index("<h2>Projects</h2>")
    pos_wiki_usage = html_out.index("wiki-usage-section")
    assert pos_token < pos_secondary < pos_activity < pos_recent < pos_projects < pos_wiki_usage
    assert "Last 7 days avg" in html_out
    assert "Knowledge" in html_out
    assert "metric-knowledge" in html_out
    assert "candidates-review-section" not in html_out


def test_home_metrics_strip_shares_analytics_tokens_card_and_card_order():
    """#321: Home primary row uses the same Tokens grid as Analytics; card order fixed."""
    usage_file = {
        "totals": {"sum": 1000},
        "by_agent": {"Claude": {"measured": 2, "known": 5}},
    }
    html = render_home_metrics_strip(
        {},
        wiki_page_count=2,
        metas_by_project={"p": [{}]},
        session_tokens_usage=usage_file,
    )
    assert "<h3 class=\"home-section-title\">Metrics</h3>" not in html
    assert "token-stat-grid" in html or "token-stat" in html
    assert "data-llmwiki-tokens-card" in html
    assert "metric-payoff" in html
    assert "analytics.html" not in html
    assert "Last 7 days avg" in html
    assert html.index("data-llmwiki-tokens-card") < html.index("Last 7 days avg")
    assert html.index("Last 7 days avg") < html.index("metric-knowledge")
    assert html.index("metric-knowledge") < html.index("metric-payoff")
    assert "sessions/day" not in html
    assert "avg sessions · tokens" not in html
    assert "Cumulative billed throughput" in html
    assert "token-stats-note" not in html


def test_home_metrics_payoff_matches_value_summary():
    usage = {
        "total_calls": 4,
        "per_tool": {
            "wiki_search": {"calls": 6, "items_returned": 0, "zero_hits": 0},
        },
    }
    html = render_home_metrics_strip(usage, wiki_page_count=3)
    assert "2.00" in html
    assert "metric-payoff" in html
    assert "retrievals ÷ 3 pages" in html
    assert "analytics.html" not in html


def test_analytics_tokens_headline_includes_coverage_hint_only_with_token_data(tmp_path: Path):
    """#323: built analytics.html shows the Tokens coverage hint when sessions carry token data and omits it otherwise."""
    with_tokens = _render_analytics(
        tmp_path,
        groups={"demo": [_analytics_session("2026-07-20", with_tokens=True)]},
    )
    assert "llmwiki-hint-trigger" in with_tokens
    assert 'aria-describedby="llmwiki-floating-hint-panel"' in with_tokens
    assert "llmwiki-floating-hint" in with_tokens
    assert "Claude Code" in with_tokens

    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    without = _render_analytics(plain_dir)
    assert "data-llmwiki-tokens-card" not in without


def test_candidates_review_section_shows_zeros_and_kinds():
    html_out = render_candidates_review_section(
        pending=3,
        stale=1,
        by_kind={"entities": 2, "concepts": 1},
        stale_days=30,
    )
    assert "candidates-review-section" in html_out
    assert 'href="candidates.html">3</a>' in html_out
    assert ">1</div>" in html_out
    assert "entities 2" in html_out
    assert "concepts 1" in html_out
    assert "llmwiki candidates list --stale" in html_out
    assert "flip-promote" in html_out
    assert 'href="candidates.html">Candidates to review</a>' in html_out


def test_candidates_review_section_empty_kinds_copy():
    html_out = render_candidates_review_section(pending=0, stale=0)
    assert "no stubs under wiki/candidates/" in html_out
    assert 'href="candidates.html">0</a>' in html_out
    assert 'Drain via <a href="candidates.html">' not in html_out


def test_analytics_mcp_heatmap_when_mcp_days_provided(tmp_path: Path):
    html_out = _render_analytics(
        tmp_path,
        wiki_value={
            "mcp_days": {
                "2026-07-18": {"mcp_calls": 2, "session_reads": 1, "doc_reads": 0},
                "2026-07-19": {"mcp_calls": 8, "session_reads": 0, "doc_reads": 3},
            },
        },
    )
    assert "Wiki MCP calls" in html_out
    assert "Session-page reads" in html_out
    assert "Doc-page reads" in html_out
    assert "heatmap-totals" in html_out
    assert "10 calls" in html_out
    assert "busiest 2026-07-19: 8" in html_out
    assert "1 reads" in html_out
    assert "3 reads" in html_out
    assert "Wiki MCP calls 2026-07-19 — 8 calls" in html_out
    assert "Wiki MCP calls 2026-07-19 — 8 sessions" not in html_out
    assert "Session-page reads 2026-07-18 — 1 reads" in html_out
    assert "Doc-page reads 2026-07-19 — 3 reads" in html_out


def _seed_token_days(vault: Path, *, day: str, amount: int, agent: str = "claude_code") -> None:
    upsert_session_tokens(
        vault,
        session_key=f"{agent}-{day}",
        agent=agent,
        totals={"input": amount, "output": 0, "cache_read": 0, "cache_creation": 0},
        fingerprint=f"fp-{agent}-{day}",
        last_activity=f"{day}T12:00:00Z",
    )


# @spec: 468-weekly-tokens-per-agent
def test_analytics_agents_tokens_heatmap_follows_agents_sessions(tmp_path: Path):  # @regression
    """Analytics shows Agents Tokens directly after Agents Sessions when a token day is positive."""
    vault = tmp_path / "vault"
    site = tmp_path / "site"
    vault.mkdir()
    site.mkdir()
    _seed_token_days(vault, day="2026-07-19", amount=800_000, agent="claude_code")
    _seed_token_days(vault, day="2026-07-19", amount=434_567, agent="cursor_cli")
    html_out = _render_analytics(
        site,
        content_root=vault,
        wiki_value={"mcp_days": {"2026-07-19": {"mcp_calls": 8}}},
    )
    pos_activity = html_out.index("Agents Sessions · last 18 months")
    pos_tokens = html_out.index("Agents Tokens · last 18 months")
    pos_weekly = html_out.index("Agents Tokens weekly · last 18 months")
    pos_mcp = html_out.index("Wiki MCP calls · last 18 months")
    assert pos_activity < pos_tokens < pos_weekly < pos_mcp
    assert "<title>Agents Tokens 2026-07-19 — 1.2M tokens</title>" in html_out
    assert '<p class="heatmap-totals muted">1.2M tokens · busiest 2026-07-19: 1.2M</p>' in html_out
    assert escape(
        "tokens land on the session's last-activity UTC day, which can differ "
        "from the session date used by Agents Sessions"
    ) in html_out


def test_analytics_activity_charts_share_one_end_date(tmp_path: Path, monkeypatch):
    """A build that crosses UTC midnight still ends every Activity chart on the same day."""
    vault = tmp_path / "vault"
    site = tmp_path / "site"
    vault.mkdir()
    site.mkdir()
    _seed_token_days(vault, day="2026-07-19", amount=100)

    class SplitClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 7, 25, 23, 59, tzinfo=tz)

    # Only build.py sees the frozen clock, so a chart that picks its own day differs.
    monkeypatch.setattr(build_mod, "datetime", SplitClock)
    html_out = _render_analytics(
        site,
        content_root=vault,
        wiki_value={"mcp_days": {
            "2026-07-19": {"mcp_calls": 8, "session_reads": 1, "doc_reads": 1},
        }},
    )
    ends = re.findall(r'role="img" aria-label="[^"]+, \S+ to (\S+)"', html_out)
    assert ends == ["2026-07-25"] * 6


# @spec: 468-weekly-tokens-per-agent
def test_analytics_omits_agents_tokens_charts_without_token_days(tmp_path: Path):  # @regression
    """Analytics omits the Agents Tokens heatmap and weekly chart when no token day total is positive."""
    vault = tmp_path / "vault"
    site = tmp_path / "site"
    vault.mkdir()
    site.mkdir()
    html_out = _render_analytics(site, content_root=vault)
    assert "Agents Sessions · last 18 months" in html_out
    assert "Agents Tokens" not in html_out


# ─── #458 acceptance: Home hint per-agent lines and docs rule ─────────
# @spec: 458-tokens-per-agent
# @regression


def test_home_metrics_hint_shows_per_agent_amounts_and_shares():  # @regression
    """Home Tokens hint contains per-agent compact amounts and integer shares from the usage file (R1 AC 1)."""
    usage_file = {
        "totals": {"sum": 10_000},
        "by_agent": {
            "claude_code": {"measured": 2, "known": 3, "totals": {"sum": 8_200}},
            "cursor_cli": {"measured": 1, "known": 1, "totals": {"sum": 1_800}},
        },
    }
    html_out = render_home_metrics_strip(
        {},
        wiki_page_count=2,
        metas_by_project={"p": [{}]},
        session_tokens_usage=usage_file,
    )
    hint_match = re.search(r'data-hint-html="([^"]+)"', html_out)
    assert hint_match, "No data-hint-html attribute found in Home metrics strip"
    hint = html_lib.unescape(hint_match.group(1))
    assert "- Claude Code: 8.2K tokens (82%)" in hint
    assert "- Cursor CLI: 1.8K tokens (18%)" in hint


def test_ui_reference_doc_states_agents_tokens_and_last_activity_rule():  # @regression
    """docs/reference/ui.md names Agents Tokens and states the last-activity UTC day rule (R5 AC 2)."""
    ui_md = (REPO_ROOT / "docs" / "reference" / "ui.md").read_text(encoding="utf-8")
    analytics = ui_md.split("\n## Analytics\n", 1)[1].split("\n## ", 1)[0]
    activity = analytics.split("\n1. **Activity**", 1)[1].split("\n2. ", 1)[0]
    assert "Agents Tokens" in activity
    assert "UTC day of last activity" in activity
    assert "Agents Sessions" in activity


# @spec: 468-weekly-tokens-per-agent
def test_ui_reference_doc_describes_the_weekly_tokens_chart():  # @regression
    """docs/reference/ui.md states the weekly chart's split, week boundaries, and when it is hidden."""
    ui_md = (REPO_ROOT / "docs" / "reference" / "ui.md").read_text(encoding="utf-8")
    analytics = ui_md.split("\n## Analytics\n", 1)[1].split("\n## ", 1)[0]
    activity = analytics.split("\n1. **Activity**", 1)[1].split("\n2. ", 1)[0]
    weekly = activity.split("- **Agents Tokens weekly**", 1)[1].split("\n", 1)[0]
    assert "stacked by agent" in weekly
    assert "Sunday to Saturday" in weekly
    assert "hidden" in weekly


def test_project_page_heatmap_is_named_agents_sessions(tmp_path: Path):  # @regression
    """The project-page session heatmap uses the Agents Sessions name in its label and tooltips."""
    out_path = build_mod.render_project_page("demo", [_analytics_session("2026-07-20")], tmp_path)
    html_out = out_path.read_text(encoding="utf-8")
    assert "Agents Sessions · last 18 months · demo" in html_out
    assert "demo agents sessions 2026-07-20 — 1 session" in html_out


# ─── #387 topic-graph vs trusted-count regression ────────────────────
# @spec: 387-pipeline-trusted-vs-topic-graph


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


def test_render_analytics_explicit_zero_topic_entities_not_overridden_by_trusted(
    tmp_path: Path,
):  # @regression
    """Analytics Knowledge card uses topic_* counts and ignores trusted_* totals even when topic counts are zero."""
    html = _render_analytics(
        tmp_path,
        wiki_value={
            "topic_entities": 0,
            "topic_concepts": 0,
            "trusted_entities": 7,
            "trusted_concepts": 4,
        },
    )
    assert "0 · 0" in html, "Knowledge card must show 0 entities and 0 concepts"
    assert "7 · 4" not in html, "trusted fallback must not leak into the Knowledge card"


def test_build_site_writes_topic_metrics_into_pipeline_and_sidecar(
    tmp_path: Path, monkeypatch
):  # @regression
    """build_site writes canonical topic_* counts (and no legacy trusted_* keys) into synth.pipeline, site sidecar, and Home/Analytics Knowledge cards."""
    vault = _seed_build_vault(tmp_path)
    entities_dir = vault / "wiki" / "entities"
    concepts_dir = vault / "wiki" / "concepts"
    entities_dir.mkdir(parents=True, exist_ok=True)
    concepts_dir.mkdir(parents=True, exist_ok=True)
    (entities_dir / "TestEntity.md").write_text(
        "---\ntitle: TestEntity\ntype: entity\nstatus: reviewed\n---\n\n# TestEntity\n",
        encoding="utf-8",
    )
    (concepts_dir / "TestConcept.md").write_text(
        "---\ntitle: TestConcept\ntype: concept\nstatus: reviewed\n---\n\n# TestConcept\n",
        encoding="utf-8",
    )
    (entities_dir / "_draft.md").write_text("WIP draft\n", encoding="utf-8")

    state_path = vault / "llmwiki-state.json"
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
    pipeline = state["synth"]["pipeline"]

    assert "trusted_entities" not in pipeline
    assert "trusted_concepts" not in pipeline
    assert pipeline["topic_entities"] == 1
    assert pipeline["topic_concepts"] == 1
    assert isinstance(pipeline["topic_other"], int)

    site_sidecar = (vault / "site" / "llmwiki-state.js").read_text(encoding="utf-8")
    assert '"trusted_entities"' not in site_sidecar
    assert '"trusted_concepts"' not in site_sidecar
    assert '"topic_entities"' in site_sidecar, "topic_entities missing from site sidecar JS"
    assert '"topic_concepts"' in site_sidecar, "topic_concepts missing from site sidecar JS"
    assert '"topic_other"' in site_sidecar, "topic_other missing from site sidecar JS"

    expected_triad = (
        f"{pipeline['topic_entities']} · {pipeline['topic_concepts']} · {pipeline['topic_other']}"
    )
    home_html = (vault / "site" / "index.html").read_text(encoding="utf-8")
    analytics_html = (vault / "site" / "analytics.html").read_text(encoding="utf-8")
    assert expected_triad in home_html, "Home Knowledge card does not match synth.pipeline topic_*"
    assert expected_triad in analytics_html, (
        "Analytics Knowledge card does not match synth.pipeline topic_*"
    )
