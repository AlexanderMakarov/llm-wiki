"""Tests for the enhanced MCP tools (v1.0, #159) and the merged
``wiki_search`` (#102).

# @spec: 415-mcp-tests-consolidate
#316
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from llmwiki.lint.rules.frontmatter_validity import FrontmatterValidity
from llmwiki.mcp.server import (
    TOOL_IMPLS,
    TOOLS,
    handle_tools_call,
    handle_tools_list,
    tool_wiki_health,
    tool_wiki_search,
)
from llmwiki.schema import ALL_PAGE_KINDS, PAGE_KINDS, SYSTEM_PAGE_KINDS
from llmwiki.search import DEFAULT_HIT_CAP, DEFAULT_PAGE_CAP
from llmwiki.search.disclosure import HITS_PER_PAGE, READ_CHARS, SEARCH_CHARS


def _search_schema() -> dict:
    return next(t for t in TOOLS if t["name"] == "wiki_search")["inputSchema"]

# ─── Registration ─────────────────────────────────────────────────────


def test_all_6_tools_registered():
    assert len(TOOLS) == 6
    names = {t["name"] for t in TOOLS}
    for required in ["wiki_search", "wiki_read_page", "wiki_health", "wiki_sync",
                      "wiki_export", "wiki_add"]:
        assert required in names


def test_search_is_the_only_search_tool():
    """One search tool spans every page kind — no separate entity search."""
    names = {t["name"] for t in TOOLS}
    assert "wiki_entity_search" not in names
    assert "wiki_entity_search" not in TOOL_IMPLS
    assert [n for n in names if "search" in n] == ["wiki_search"]


def test_all_tools_have_impl():
    for tool in TOOLS:
        assert tool["name"] in TOOL_IMPLS


def test_search_and_read_are_advertised_as_read_only():
    listed = {t["name"]: t for t in handle_tools_list({})["tools"]}
    for name in ("wiki_search", "wiki_read_page"):
        assert listed[name]["annotations"]["readOnlyHint"] is True
    for name in ("wiki_sync", "wiki_add"):
        assert not listed[name].get("annotations", {}).get("readOnlyHint")


def test_search_and_read_descriptions_point_at_each_other():
    listed = {t["name"]: t for t in handle_tools_list({})["tools"]}
    search, read = listed["wiki_search"], listed["wiki_read_page"]
    assert "wiki_read_page" in search["description"]
    assert "wiki_search" in read["description"]
    assert f"{DEFAULT_PAGE_CAP} pages" in search["description"]
    assert f"{DEFAULT_HIT_CAP} matching lines" in search["description"]
    assert f"{HITS_PER_PAGE} pages at a time" in search["description"]
    assert f"{SEARCH_CHARS:,} characters" in search["description"]
    assert f"{READ_CHARS:,} characters" in read["description"]
    # Each also says how to get the rest.  @spec: 390-search-progressive-disclosure
    assert "`offset`" in search["description"]
    assert "how to continue" in read["description"]
    assert search["inputSchema"]["required"] == []
    assert "vault" in read["inputSchema"]["properties"]["path"]["description"]


# ─── wiki_confidence ─────────────────────────────────────────────────


def test_confidence_filter_by_min(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\ntype: entity\nconfidence: 0.9\n---\n', encoding="utf-8"
    )
    (wiki / "b.md").write_text(
        '---\ntitle: "B"\ntype: entity\nconfidence: 0.3\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({
            "mode": "filter", "filter_by": "confidence", "min_confidence": 0.8,
        })
    text = result["content"][0]["text"]
    assert "a.md" in text
    assert "b.md" not in text


def test_confidence_filter_by_max(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "low.md").write_text(
        '---\ntitle: "L"\ntype: entity\nconfidence: 0.3\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({
            "mode": "filter", "filter_by": "confidence", "max_confidence": 0.5,
        })
    assert "low.md" in result["content"][0]["text"]


def test_confidence_skips_pages_without_field(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\ntype: entity\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"mode": "filter", "filter_by": "confidence"})
    assert "0 pages" in result["content"][0]["text"]


def test_confidence_handles_invalid_value(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\ntype: entity\nconfidence: high\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"mode": "filter", "filter_by": "confidence"})
    assert "0 pages" in result["content"][0]["text"]


# ─── wiki_lifecycle ──────────────────────────────────────────────────


def test_lifecycle_requires_state():
    result = tool_wiki_search({"mode": "filter", "filter_by": "lifecycle"})
    assert result.get("isError") is True


def test_lifecycle_filters_by_state(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\nlifecycle: draft\n---\n', encoding="utf-8"
    )
    (wiki / "b.md").write_text(
        '---\ntitle: "B"\nlifecycle: verified\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({
            "mode": "filter", "filter_by": "lifecycle", "state": "draft",
        })
    text = result["content"][0]["text"]
    assert "a.md" in text
    assert "b.md" not in text


def test_lifecycle_empty_state(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({
            "mode": "filter", "filter_by": "lifecycle", "state": "verified",
        })
    assert "0 pages" in result["content"][0]["text"]


# ─── wiki_health totals (was wiki_dashboard) ─────────────────────────


def test_health_totals_counts_pages_and_candidates(tmp_path: Path):
    wiki = tmp_path / "wiki"
    (wiki / "entities").mkdir(parents=True)
    (wiki / "sources").mkdir(parents=True)
    (wiki / "candidates").mkdir(parents=True)
    (wiki / "entities" / "a.md").write_text(
        '---\ntitle: "A"\ntype: entity\n---\n', encoding="utf-8"
    )
    (wiki / "sources" / "s.md").write_text(
        '---\ntitle: "S"\ntype: source\n---\n', encoding="utf-8"
    )
    (wiki / "candidates" / "stub.md").write_text(
        '---\ntitle: "Stub"\n---\n', encoding="utf-8"
    )
    (wiki / "candidates" / "_context.md").write_text("# context\n", encoding="utf-8")
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_health({})
    payload = json.loads(result["content"][0]["text"])
    assert payload["totals"]["wiki_pages"] == 4
    assert payload["totals"]["sources"] == 1
    assert payload["totals"]["pending_candidates"] == 1


def test_health_handles_empty_wiki(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_health({})
    payload = json.loads(result["content"][0]["text"])
    assert payload["totals"]["wiki_pages"] == 0


# ─── wiki_search (merged, #102) ──────────────────────────────────────


def _seed_kinds_vault(root: Path) -> None:
    """One page per kind, all mentioning "harbour" somewhere."""
    wiki = root / "wiki"
    (wiki / "entities").mkdir(parents=True)
    (wiki / "concepts").mkdir(parents=True)
    (wiki / "projects").mkdir(parents=True)
    (wiki / "entities" / "Harbour.md").write_text(
        '---\ntitle: "Harbour"\ntype: entity\n---\n\n# Harbour\n\nA port.\n',
        encoding="utf-8",
    )
    (wiki / "concepts" / "Docking.md").write_text(
        '---\ntitle: "Docking"\ntype: concept\n---\n\n'
        "# Docking\n\nShips dock at a harbour when they arrive.\n",
        encoding="utf-8",
    )
    (wiki / "projects" / "ferry-line.md").write_text(
        '---\ntitle: "Ferry Line"\ntype: project\n---\n\n'
        "# Ferry Line\n\nRuns between one harbour and the next.\n",
        encoding="utf-8",
    )


def _search_text(result: dict) -> str:
    return result["content"][0]["text"]


def _pages_in_order(result: dict) -> list[str]:
    """Ordered page paths from the page-level rendering."""
    return re.findall(r"^(\S+\.md)(?: — |$)", _search_text(result), re.MULTILINE)


def test_search_spans_every_kind(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour"})
    pages = _pages_in_order(result)
    assert len(pages) == 3
    assert any("entities" in p for p in pages)
    assert any("concepts" in p for p in pages)
    assert any("projects" in p for p in pages)


def test_search_kind_narrows_to_one_page_kind(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "kind": "concept"})
    pages = _pages_in_order(result)
    assert pages == ["wiki/concepts/Docking.md"]


def test_search_kind_accepts_project(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "kind": "project"})
    assert _pages_in_order(result) == ["wiki/projects/ferry-line.md"]


def test_search_unknown_kind_is_rejected(tmp_path: Path):
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "kind": "banana"})
    assert result.get("isError") is True
    assert "unknown kind" in _search_text(result)


def test_search_name_match_ranks_above_body_match(tmp_path: Path):
    wiki = tmp_path / "wiki"
    (wiki / "entities").mkdir(parents=True)
    (wiki / "concepts").mkdir(parents=True)
    (wiki / "entities" / "Beacon.md").write_text(
        '---\ntitle: "Beacon"\ntype: entity\n---\n\n# Beacon\n\nA light.\n',
        encoding="utf-8",
    )
    # Sorts ahead of the name match on path alone, so only the
    # name-before-body rule can put the entity page first.
    (wiki / "concepts" / "Anchoring.md").write_text(
        '---\ntitle: "Anchoring"\ntype: concept\n---\n\n'
        "# Anchoring\n\nWe anchored past the beacon at dusk.\n",
        encoding="utf-8",
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "beacon"})
    pages = _pages_in_order(result)
    assert pages == ["wiki/entities/Beacon.md", "wiki/concepts/Anchoring.md"]


def test_search_returns_name_match_without_body_hit(tmp_path: Path):
    """A page whose path matches but whose text never does still comes back."""
    wiki = tmp_path / "wiki"
    (wiki / "entities").mkdir(parents=True)
    (wiki / "entities" / "Lighthouse.md").write_text(
        '---\ntitle: "Keeper"\ntype: entity\n---\n\n# Keeper\n\nTends the lamp.\n',
        encoding="utf-8",
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "lighthouse"})
    text = _search_text(result)
    assert _pages_in_order(result) == ["wiki/entities/Lighthouse.md"]
    assert not [ln for ln in text.splitlines() if ln.startswith("  :")]


def test_search_results_are_page_level(tmp_path: Path):
    """`path — title` with matching lines indented beneath it."""
    wiki = tmp_path / "wiki"
    (wiki / "concepts").mkdir(parents=True)
    (wiki / "concepts" / "Tides.md").write_text(
        '---\ntitle: "Flow"\ntype: concept\n---\n\n'
        "# Ebb and flow\n\nspring tide\nneap tide\n",
        encoding="utf-8",
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "tide"})
    text = _search_text(result)
    assert "wiki/concepts/Tides.md — Flow [concept]" in text
    assert "  :8: spring tide" in text
    assert "  :9: neap tide" in text


def _seed_source_corpora(root: Path) -> None:
    """A wiki source page and the raw transcript behind it.

    Both carry ``type: source`` — the raw converter stamps it, which is why
    ``kind`` and ``include_raw`` compose instead of excluding each other.
    """
    sources = root / "wiki" / "sources"
    sources.mkdir(parents=True)
    (sources / "ferry-log.md").write_text(
        '---\ntitle: "Ferry log"\ntype: source\n---\n\n'
        "## Summary\n\nThe crew reached the harbour at dawn.\n",
        encoding="utf-8",
    )
    sessions = root / "raw" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "2026-01-01T09-00-ferry.md").write_text(
        '---\ntitle: "Ferry session"\ntype: source\n---\n\n'
        "We sailed into the harbour.\n",
        encoding="utf-8",
    )


RAW_FERRY = "raw/sessions/2026-01-01T09-00-ferry.md"
WIKI_FERRY = "wiki/sources/ferry-log.md"


def test_search_kind_source_with_include_raw_spans_both_corpora(tmp_path: Path):
    """`kind` filters, `include_raw` selects corpora — they compose."""
    _seed_kinds_vault(tmp_path)
    _seed_source_corpora(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search(
            {"term": "harbour", "kind": "source", "include_raw": True}
        )
    assert result.get("isError") is not True
    assert sorted(_pages_in_order(result)) == [RAW_FERRY, WIKI_FERRY]


def test_search_kind_no_raw_file_declares_yields_empty_raw_contribution(
    tmp_path: Path,
):
    """A kind no raw file carries just contributes nothing — not an error."""
    _seed_kinds_vault(tmp_path)
    _seed_source_corpora(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search(
            {"term": "harbour", "kind": "project", "include_raw": True}
        )
    assert result.get("isError") is not True
    assert _pages_in_order(result) == ["wiki/projects/ferry-line.md"]


def test_search_include_raw_without_kind_scans_everything(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    _seed_source_corpora(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "include_raw": True})
    pages = _pages_in_order(result)
    assert RAW_FERRY in pages
    assert WIKI_FERRY in pages
    assert "wiki/entities/Harbour.md" in pages


def test_search_kind_without_include_raw_stays_wiki_only(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    _seed_source_corpora(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "kind": "source"})
    assert _pages_in_order(result) == [WIKI_FERRY]


def test_search_kind_schema_offers_project(tmp_path: Path):
    schema = _search_schema()
    assert "term" in schema["properties"]
    assert "project" in schema["properties"]
    assert "project" in schema["properties"]["kind"]["enum"]
    assert "entity" in schema["properties"]["kind"]["enum"]


# ─── page-kind vocabulary ────────────────────────────────────────────


def test_page_kinds_are_sourced_from_the_schema_module():
    """One vocabulary, two consumers: the public MCP input schema and the
    lint rule that validates frontmatter. Editing a lint rule must not be
    able to change the tool contract."""
    assert _search_schema()["properties"]["kind"]["enum"] == list(PAGE_KINDS)
    assert FrontmatterValidity.VALID_TYPES == set(ALL_PAGE_KINDS)


def test_search_does_not_offer_system_page_kinds():
    """``navigation`` and ``context`` are build/query machinery, not a kind
    anyone searches *for* — advertising them invites a filter that returns
    only plumbing."""
    offered = set(_search_schema()["properties"]["kind"]["enum"])
    assert not offered & set(SYSTEM_PAGE_KINDS)
    for kind in SYSTEM_PAGE_KINDS:
        result = tool_wiki_search({"term": "harbour", "kind": kind})
        assert result.get("isError") is True
        assert "unknown kind" in _search_text(result)


def test_unfiltered_search_still_reaches_system_pages(tmp_path: Path):
    """Excluding a kind from the filter must not exclude it from search."""
    entities = tmp_path / "wiki" / "entities"
    entities.mkdir(parents=True)
    (entities / "_context.md").write_text(
        '---\ntitle: "Entities"\ntype: context\n---\n\n'
        "Harbour towns and the people who run them.\n",
        encoding="utf-8",
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour"})
    assert "wiki/entities/_context.md" in _search_text(result)


# ─── machine-readable mode + telemetry ───────────────────────────────


def test_search_json_format_returns_a_parseable_payload(tmp_path: Path):
    """Prose is for a reader; a caller that parses gets structure instead of
    a JSONDecodeError."""
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "format": "json"})
    payload = json.loads(_search_text(result))
    assert payload["term"] == "harbour"
    assert payload["kind"] is None
    assert payload["include_raw"] is False
    assert payload["truncated"] is False
    assert payload["budget_exhausted"] is False
    assert payload["skipped_oversize_files"] == 0
    docking = next(pg for pg in payload["pages"]
                   if pg["path"] == "wiki/concepts/Docking.md")
    assert docking["title"] == "Docking"
    assert docking["name_match"] is False
    assert [ln["line"] for ln in docking["lines"]] == [8]
    assert "harbour" in docking["lines"][0]["text"]


def test_search_json_format_keeps_the_documented_ranking(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour", "format": "json"})
    pages = json.loads(_search_text(result))["pages"]
    assert pages[0]["path"] == "wiki/entities/Harbour.md"
    assert pages[0]["name_match"] is True


def test_search_unknown_format_is_rejected(tmp_path: Path):
    result = tool_wiki_search({"term": "harbour", "format": "yaml"})
    assert result.get("isError") is True
    assert "unknown format" in _search_text(result)


def test_search_format_is_advertised_in_the_schema():
    fmt = _search_schema()["properties"]["format"]
    assert fmt["enum"] == ["text", "json"]
    assert fmt["default"] == "text"


def test_search_reports_result_rows_to_telemetry(tmp_path: Path):
    """``hits`` feeds one persisted series shared with every other tool, so
    it stays in result-row units — one per matching line, plus one for a
    page matched by name alone, which renders as a bare header."""
    wiki = tmp_path / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "notes.md").write_text("alpha tide\nbeta tide\n", encoding="utf-8")
    (wiki / "tide-brief.md").write_text("nothing here\n", encoding="utf-8")
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "tide"})
    assert result["_hits"] == 3


# ─── one answer holds a short page of results ────────────────────────


@pytest.fixture(scope="module")
def many_matches(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """25 pages with the word, in title and body, five lines each. Long Cyrillic
    lines keep ten results from fitting in one answer. Read-only."""
    root = tmp_path_factory.mktemp("many-matches")
    concepts = root / "wiki" / "concepts"
    concepts.mkdir(parents=True)
    for i in range(25):
        name = f"Lantern{i:02d}" if i % 5 == 0 else f"Page{i:02d}"
        lines = [f"строка {n} {'длинный текст ' * 20} lantern {'хвост ' * 40}" for n in range(5)]
        (concepts / f"{name}.md").write_text(
            f'---\ntitle: "Заметка {i}"\ntype: concept\n---\n\n' + "\n".join(lines) + "\n",
            encoding="utf-8",
        )
    return root


#: Names first, then body-only matches, each group by path.
MANY_MATCHES_ORDER = (
    [f"wiki/concepts/Lantern{i:02d}.md" for i in range(0, 25, 5)]
    + [f"wiki/concepts/Page{i:02d}.md" for i in range(25) if i % 5]
)


def _call(name: str, **args) -> dict:
    return handle_tools_call({"name": name, "arguments": args})


def _next_offset(text: str, fmt: str) -> int | None:
    if fmt == "json":
        return json.loads(text)["next_offset"]
    found = re.search(r"repeat this search with offset=(\d+)", text)
    return int(found.group(1)) if found else None


def _listed(result: dict, fmt: str) -> list[str]:
    if fmt == "json":
        return [pg["path"] for pg in json.loads(_search_text(result))["pages"]]
    return _pages_in_order(result)


@pytest.mark.parametrize("fmt", ["text", "json"])
def test_following_the_offset_lists_every_page_once_in_order(
    many_matches: Path, monkeypatch, fmt: str,
):
    """Each answer stays in its limits, and together they give the whole result."""
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", many_matches)
    monkeypatch.setattr("llmwiki.mcp.server.TELEMETRY_ENABLED", False)
    seen: list[str] = []
    offset: int | None = 0
    while offset is not None:
        result = _call("wiki_search", term="lantern", format=fmt, offset=offset)
        listed = _listed(result, fmt)
        assert 1 <= len(listed) <= HITS_PER_PAGE
        assert len(_search_text(result)) <= SEARCH_CHARS
        seen += listed
        offset = _next_offset(_search_text(result), fmt)
    assert seen == MANY_MATCHES_ORDER


def test_text_answer_shows_kind_two_lines_and_what_is_left(many_matches: Path):
    with patch("llmwiki.mcp.server.REPO_ROOT", many_matches):
        text = _search_text(tool_wiki_search({"term": "lantern"}))
    assert text.startswith("25 page(s) matching 'lantern':")
    first = text.split("\n\n")[1].splitlines()
    assert first[0] == "wiki/concepts/Lantern00.md — Заметка 0 [concept]"
    assert [ln.split()[0] for ln in first[1:3]] == [":6:", ":7:"]
    assert all("lantern" in ln and len(ln) < 220 for ln in first[1:3])
    assert first[3:] == ["  +3 more matching lines"]
    shown = text.count("[concept]")
    assert f"Showing 1–{shown} of 25 pages." in text
    assert "wiki_read_page" in text


def test_json_answer_carries_kind_and_what_is_left(many_matches: Path):
    with patch("llmwiki.mcp.server.REPO_ROOT", many_matches):
        payload = json.loads(_search_text(tool_wiki_search({"term": "lantern", "format": "json"})))
    assert payload["total_pages"] == 25
    assert payload["total_is_minimum"] is False
    assert payload["truncated"] is False
    assert payload["next_offset"] == len(payload["pages"])
    first = payload["pages"][0]
    assert (first["kind"], first["more_lines"]) == ("concept", 3)
    assert [ln["line"] for ln in first["lines"]] == [6, 7]


def test_complete_answer_does_not_suggest_more(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        text = _search_text(tool_wiki_search({"term": "harbour"}))
    assert text.startswith("3 page(s)")
    assert "Showing" not in text and "offset" not in text


@pytest.mark.parametrize("fmt", ["text", "json"])
def test_offset_past_the_end_is_not_a_miss(many_matches: Path, fmt: str):
    with patch("llmwiki.mcp.server.REPO_ROOT", many_matches):
        result = tool_wiki_search({"term": "lantern", "format": fmt, "offset": 25})
    text = _search_text(result)
    assert result["isError"] is False
    assert _listed(result, fmt) == [] and _next_offset(text, fmt) is None
    if fmt == "json":
        assert json.loads(text)["total_pages"] == 25
    else:
        assert text.startswith("25 page(s)") and "No more results" in text
    assert result["_hits"] is None


@pytest.mark.parametrize("cap", ["_SEARCH_PAGE_CAP", "_MCP_SCAN_AGGREGATE_BYTES"])
def test_stopped_count_is_called_a_minimum(many_matches: Path, monkeypatch, cap: str):
    """A search that stopped early, on either limit, says "at least"."""
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", many_matches)
    monkeypatch.setattr(f"llmwiki.mcp.server.{cap}", 20 if cap == "_SEARCH_PAGE_CAP" else 100_000)
    text = _search_text(tool_wiki_search({"term": "lantern"}))
    payload = json.loads(_search_text(tool_wiki_search({"term": "lantern", "format": "json"})))
    assert payload["total_is_minimum"] is True
    assert f"of at least {payload['total_pages']} pages." in text


def test_line_count_is_a_minimum_when_the_line_cap_was_hit(many_matches: Path, monkeypatch):
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", many_matches)
    monkeypatch.setattr("llmwiki.mcp.server._SEARCH_HIT_CAP", 4)
    text = _search_text(tool_wiki_search({"term": "lantern"}))
    assert "  +2 or more matching lines" in text.splitlines()


@pytest.mark.parametrize("value", [-1, True, 1.5, "10"])
def test_invalid_offset_is_an_error(many_matches: Path, value):
    with patch("llmwiki.mcp.server.REPO_ROOT", many_matches):
        result = tool_wiki_search({"term": "lantern", "offset": value})
    assert result["isError"] is True
    assert "offset must be a whole number, 0 or more" in _search_text(result)


@pytest.mark.parametrize("budget_hit", [False, True], ids=["line-cap", "corpus-budget"])
def test_short_answer_from_a_stopped_search_does_not_look_complete(
    many_matches: Path, monkeypatch, budget_hit: bool,
):
    """Few pages can be listed because the search stopped, not because few match."""
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", many_matches)
    if budget_hit:
        first = sorted((many_matches / "wiki").rglob("*.md"))[0]
        monkeypatch.setattr(
            "llmwiki.mcp.server._MCP_SCAN_AGGREGATE_BYTES", first.stat().st_size + 1)
    else:
        monkeypatch.setattr("llmwiki.mcp.server._SEARCH_HIT_CAP", 4)
    text = _search_text(tool_wiki_search({"term": "lantern"}))
    assert _next_offset(text, "text") is None
    count = int(text.split()[0])
    assert 0 < count < 25
    assert f"of at least {count} pages." in text and "more pages may match" in text


@pytest.mark.parametrize("fmt", ["text", "json"])
@pytest.mark.parametrize("depth", [100, 19_795, 60_000])
def test_search_position_opens_at_a_match_deep_in_a_long_line(
    tmp_path: Path, monkeypatch, fmt: str, depth: int,
):
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", tmp_path)
    page = tmp_path / "wiki" / "deep.md"
    page.parent.mkdir()
    page.write_text("top\n" + "a" * depth + "needle" + "b" * 30_000 + "\n", encoding="utf-8")
    answer = _search_text(tool_wiki_search({"term": "needle", "format": fmt}))
    if fmt == "json":
        found = json.loads(answer)["pages"][0]["lines"][0]
        args = {"start_line": found["line"], "start_char": found.get("start_char", 0)}
    else:
        line, char = re.search(r"^  :(\d+)(?: \(start_char=(\d+)\))?:", answer, re.M).groups()
        args = {"start_line": int(line), "start_char": int(char or 0)}
    assert ("start_char" in answer.split("Open a result")[0]) is (depth > 1_000)
    assert "needle" in _search_text(_call("wiki_read_page", path="wiki/deep.md", **args))


# ─── wiki_read_page in parts ─────────────────────────────────────────

LONG_PAGE = "raw/sessions/2026-01-02T09-00-long.md"


@pytest.fixture(scope="module")
def long_page(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A session with odd line breaks, a line over the read limit, and the word
    "marker" once, on line 840. Read-only."""
    root = tmp_path_factory.mktemp("long-page")
    lines = [f"entry {n} some words" for n in range(1, 2001)]
    lines[99] = "one\x0ctwo\u2028three"  # three lines by the search rule
    lines[837] = "here is the marker"  # so this is line 840
    lines[1499] = "я" * (READ_CHARS * 2 + 50)
    path = root / LONG_PAGE
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    (root / "wiki").mkdir()
    (root / "wiki" / "short.md").write_text("no newline at the end", encoding="utf-8")
    return root


_FOOTER = re.compile(r"\n\n\[(Lines? [^\n]*)\]\Z")


def _read_to_the_end(start_line: int = 1) -> tuple[str, list[str]]:
    """Follow the footers from ``start_line``: the joined text and the footers."""
    text, footers, args = "", [], {"start_line": start_line}
    while args:
        assert len(footers) < 100, "the footers never reach the end of the page"
        result = _call("wiki_read_page", path=LONG_PAGE, **args)
        assert result["isError"] is False
        answer = _search_text(result)
        assert len(answer) <= READ_CHARS
        footer = _FOOTER.search(answer)
        text += answer[: footer.start()]
        footers.append(footer.group(1))
        args = {k: int(v) for k, v in re.findall(r"(start_\w+)=(\d+)", footer.group(1))}
    return text, footers


def test_following_the_footer_reads_the_whole_page(long_page: Path, monkeypatch):
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", long_page)
    monkeypatch.setattr("llmwiki.mcp.server.TELEMETRY_ENABLED", False)
    text, footers = _read_to_the_end()
    assert text == (long_page / LONG_PAGE).read_text(encoding="utf-8")
    assert footers[0].startswith("Lines 1–") and "of 2002" in footers[0]
    assert any("start_char=" in f for f in footers)
    assert footers[-1].endswith("of 2002. End of page.")


def test_line_number_from_a_search_opens_that_line(long_page: Path, monkeypatch):
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", long_page)
    monkeypatch.setattr("llmwiki.mcp.server.TELEMETRY_ENABLED", False)
    found = json.loads(_search_text(
        _call("wiki_search", term="marker", include_raw=True, format="json")))
    line = found["pages"][0]["lines"][0]["line"]
    assert line == 840
    answer = _search_text(_call("wiki_read_page", path=LONG_PAGE, start_line=line))
    assert answer.startswith("here is the marker\n")


def test_short_page_is_returned_unchanged(long_page: Path, monkeypatch):
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", long_page)
    assert _search_text(_call("wiki_read_page", path="wiki/short.md")) == "no newline at the end"


@pytest.mark.parametrize(("args", "message"), [
    ({"start_line": 2003}, "the page has 2002 line(s)"),
    ({"start_line": 1, "start_char": 500}, "start_char=500 is past the end of line 1"),
    ({"start_line": 0}, "start_line must be a whole number, 1 or more"),
    ({"start_line": True}, "start_line must be a whole number"),
    ({"start_line": "5"}, "start_line must be a whole number"),
    ({"start_char": -1}, "start_char must be a whole number, 0 or more"),
    ({"start_char": 1.5}, "start_char must be a whole number"),
])
def test_invalid_read_position_is_an_error(long_page: Path, monkeypatch, args, message):
    monkeypatch.setattr("llmwiki.mcp.server.REPO_ROOT", long_page)
    result = _call("wiki_read_page", path=LONG_PAGE, **args)
    assert result["isError"] is True
    assert message in _search_text(result)


# ─── missed phrase ───────────────────────────────────────────────────


@pytest.mark.parametrize("term", ["harbour quota", '"harbour quota"', "  harbour \t quota "])
def test_missed_phrase_suggests_one_distinctive_word(tmp_path: Path, term: str):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": term})
    hints = [ln for ln in _search_text(result).splitlines()
             if "one distinctive word" in ln]
    assert len(hints) == 1
    assert "match literally" in hints[0]
    assert result["_hits"] == 0


@pytest.mark.parametrize("term", [
    "zzzabsent", '"zzzabsent"', '" zzzabsent "', "zzz-absent",  # one word, missed
    "ferry line", "harbour",  # found
])
def test_missed_word_or_found_term_gets_no_hint(tmp_path: Path, term: str):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": term})
    text = _search_text(result)
    assert "budget_exhausted: false" in text
    assert "distinctive word" not in text


def test_missed_phrase_adds_no_hint_to_json(tmp_path: Path):
    _seed_kinds_vault(tmp_path)
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"term": "harbour quota", "format": "json"})
    assert json.loads(_search_text(result)) == {
        "term": "harbour quota",
        "kind": None,
        "include_raw": False,
        "total_pages": 0,
        "total_is_minimum": False,
        "offset": 0,
        "next_offset": None,
        "pages": [],
        "truncated": False,
        "budget_exhausted": False,
        "skipped_oversize_files": 0,
    }
    assert result["_hits"] == 0


# ─── wiki_category_browse ────────────────────────────────────────────


def test_category_browse_lists_all(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\ntags: [flutter, mobile]\n---\n', encoding="utf-8"
    )
    (wiki / "b.md").write_text(
        '---\ntitle: "B"\ntags: [flutter]\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({"mode": "filter", "filter_by": "tag"})
    text = result["content"][0]["text"]
    assert "flutter" in text
    assert "mobile" in text


def test_category_browse_specific_tag(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\ntags: [flutter]\n---\n', encoding="utf-8"
    )
    (wiki / "b.md").write_text(
        '---\ntitle: "B"\ntags: [python]\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({
            "mode": "filter", "filter_by": "tag", "tag": "flutter",
        })
    text = result["content"][0]["text"]
    assert "a.md" in text
    assert "b.md" not in text


def test_category_browse_min_count(tmp_path: Path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "a.md").write_text(
        '---\ntitle: "A"\ntags: [popular]\n---\n', encoding="utf-8"
    )
    (wiki / "b.md").write_text(
        '---\ntitle: "B"\ntags: [popular]\n---\n', encoding="utf-8"
    )
    (wiki / "c.md").write_text(
        '---\ntitle: "C"\ntags: [lonely]\n---\n', encoding="utf-8"
    )
    with patch("llmwiki.mcp.server.REPO_ROOT", tmp_path):
        result = tool_wiki_search({
            "mode": "filter", "filter_by": "tag", "min_count": 2,
        })
    text = result["content"][0]["text"]
    assert "popular" in text
    assert "lonely" not in text
