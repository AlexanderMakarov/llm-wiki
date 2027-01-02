"""Tests for local-only MCP usage telemetry (#26).

Collection is per-process append-only JSONL under ``<root>/usage/``,
merged at read time; aggregation folds the records into totals and a
kept-forever rollup so raw logs can be rotated.

# @spec: 415-mcp-tests-consolidate
#316
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from llmwiki import usage
from llmwiki.mcp import server
from llmwiki.usage import ENTITY_TOOLS, aggregate, is_entity_tool, merge_aggregates


def test_entity_tools_keeps_names_the_server_no_longer_serves():
    """``ENTITY_TOOLS`` classifies persisted records, not the live tool
    surface. Dropping a name that appears in stored logs would relabel
    already-reported history and move figures a user has already read."""
    assert is_entity_tool("wiki_entity_search")


def _read_lines(p: Path) -> list[dict]:
    return [json.loads(ln) for ln in p.read_text().splitlines() if ln.strip()]


# ─── UsageRecorder ────────────────────────────────────────────────────────

def test_recorder_writes_per_process_file(tmp_path: Path):
    rec = usage.UsageRecorder(
        tmp_path, pid=51119, started="2026-07-16T09:00:00Z",
    )
    rec.record(tool="wiki_search", query="sync", hits=3,
               resp_bytes=18432, duration_ms=210, ts="2026-07-16T12:00:00Z",
               caller_project="sde-automation",
               caller_source=usage.CALLER_CLIENT_ROOT)

    files = list((tmp_path / "usage").glob("mcp-*.jsonl"))
    assert len(files) == 1
    # pid + start stamp are encoded in the filename so two processes never
    # collide on the same file.
    assert "51119" in files[0].name
    rows = _read_lines(files[0])
    assert rows == [{
        "ts": "2026-07-16T12:00:00Z",
        "tool": "wiki_search",
        "query": "sync",
        "hits": 3,
        "resp_bytes": 18432,
        "duration_ms": 210,
        "caller_project": "sde-automation",
        "caller_source": "client-root",
        "server_pid": 51119,
        "server_started": "2026-07-16T09:00:00Z",
    }]


def test_recorder_appends_multiple_records(tmp_path: Path):
    rec = usage.UsageRecorder(tmp_path, pid=1, started="2026-07-16T09:00:00Z")
    rec.record(tool="wiki_query", hits=0, resp_bytes=10, duration_ms=5)
    rec.record(tool="wiki_query", hits=2, resp_bytes=20, duration_ms=7)
    files = list((tmp_path / "usage").glob("mcp-*.jsonl"))
    assert len(files) == 1
    assert len(_read_lines(files[0])) == 2


def test_record_never_raises_on_bad_dir(tmp_path: Path):
    # A file where the usage dir should be → mkdir fails; telemetry must
    # swallow it rather than break the tool call.
    (tmp_path / "usage").write_text("i am a file, not a dir")
    rec = usage.UsageRecorder(tmp_path, pid=1, started="2026-07-16T09:00:00Z")
    rec.record(tool="wiki_query", hits=1, resp_bytes=1, duration_ms=1)  # no raise


# ─── iter_records / merge across processes ────────────────────────────────

def test_iter_records_merges_all_process_files(tmp_path: Path):
    usage.UsageRecorder(tmp_path, pid=1, started="2026-07-16T09:00:00Z").record(
        tool="wiki_search", hits=1, resp_bytes=5, duration_ms=1)
    usage.UsageRecorder(tmp_path, pid=2, started="2026-07-16T09:02:00Z").record(
        tool="wiki_query", hits=2, resp_bytes=6, duration_ms=1)
    tools = sorted(r["tool"] for r in usage.iter_records(tmp_path))
    assert tools == ["wiki_query", "wiki_search"]


def test_iter_records_skips_malformed_lines(tmp_path: Path):
    d = tmp_path / "usage"
    d.mkdir()
    (d / "mcp-1-x.jsonl").write_text(
        '{"tool": "wiki_search", "hits": 1}\nnot json\n{"tool": "wiki_query", "hits": 0}\n'
    )
    tools = sorted(r["tool"] for r in usage.iter_records(tmp_path))
    assert tools == ["wiki_query", "wiki_search"]


def test_iter_records_empty_when_no_dir(tmp_path: Path):
    assert list(usage.iter_records(tmp_path)) == []


# ─── aggregate ────────────────────────────────────────────────────────────

def test_aggregate_totals_per_tool_and_project():
    records = [
        {"tool": "wiki_search", "hits": 3, "resp_bytes": 100, "caller_project": "a", "caller_source": "client-root"},
        {"tool": "wiki_search", "hits": 0, "resp_bytes": 50, "caller_project": "a", "caller_source": "client-root"},
        {"tool": "wiki_query", "hits": 2, "resp_bytes": 200, "caller_project": "b", "caller_source": "client-root"},
    ]
    agg = usage.aggregate(records)
    assert agg["total_calls"] == 3
    assert agg["total_resp_bytes"] == 350
    assert agg["per_tool"]["wiki_search"]["calls"] == 3
    assert agg["per_tool"]["wiki_search"]["zero_hits"] == 1
    assert agg["per_tool"]["wiki_search"]["zero_hit_rate"] == 1 / 3
    assert agg["per_tool"]["wiki_search"]["resp_bytes"] == 350
    assert agg["per_project"]["a"]["calls"] == 2
    assert agg["per_project"]["b"]["calls"] == 1


def test_aggregate_empty():
    agg = usage.aggregate([])
    assert agg["total_calls"] == 0
    assert agg["total_resp_bytes"] == 0
    assert agg["per_tool"] == {}
    assert agg["per_project"] == {}


def test_aggregate_unknown_fields_default():
    # Missing tool / project / hits fall back sanely.
    agg = usage.aggregate([{"resp_bytes": 5}])
    assert agg["per_tool"]["unknown"]["calls"] == 1
    assert agg["per_project"]["unknown"]["calls"] == 1
    # hits absent → not counted as a zero-hit (unknown, not a miss)
    assert agg["per_tool"]["unknown"]["zero_hits"] == 0


# ─── merge_aggregates ─────────────────────────────────────────────────────

def test_merge_aggregates_sums_counters():
    a = usage.aggregate([
        {"tool": "wiki_search", "hits": 1, "resp_bytes": 10, "caller_project": "p", "caller_source": "client-root"},
    ])
    b = usage.aggregate([
        {"tool": "wiki_search", "hits": 0, "resp_bytes": 5, "caller_project": "p", "caller_source": "client-root"},
        {"tool": "wiki_query", "hits": 3, "resp_bytes": 7, "caller_project": "q", "caller_source": "client-root"},
    ])
    m = usage.merge_aggregates(a, b)
    assert m["total_calls"] == 3
    assert m["total_resp_bytes"] == 22
    assert m["per_tool"]["wiki_search"]["calls"] == 3
    assert m["per_tool"]["wiki_search"]["zero_hits"] == 1
    assert m["per_tool"]["wiki_search"]["zero_hit_rate"] == 1 / 3
    assert m["per_project"]["q"]["calls"] == 1


# ─── compact / rollup ─────────────────────────────────────────────────────

def _record_at(root: Path, *, pid: int, started: str, ts: str, tool: str,
               hits: int = 1, resp_bytes: int = 10) -> None:
    usage.UsageRecorder(root, pid=pid, started=started).record(
        tool=tool, hits=hits, resp_bytes=resp_bytes, duration_ms=1, ts=ts)


def test_compact_folds_old_month_and_keeps_current(tmp_path: Path):
    # A June-only file and a July file, both keyed by their record ts.
    _record_at(tmp_path, pid=1, started="2026-06-30T09:00:00Z",
               ts="2026-06-30T09:00:00Z", tool="wiki_search")
    _record_at(tmp_path, pid=2, started="2026-07-16T09:00:00Z",
               ts="2026-07-16T09:00:00Z", tool="wiki_query", resp_bytes=20)

    usage.compact(tmp_path, now_month="2026-07")

    remaining = {p.name for p in (tmp_path / "usage").glob("mcp-*.jsonl")}
    # June file folded + deleted; July file (still being written) kept.
    assert len(remaining) == 1
    assert any("2026-07" in n for n in remaining)

    rollup = usage.load_rollup(tmp_path)
    assert rollup["total_calls"] == 1
    assert rollup["per_tool"]["wiki_search"]["calls"] == 1


def test_compact_keys_off_record_ts_not_filename(tmp_path: Path):
    # A file NAMED June but still receiving July calls (a long-lived server
    # that started last month) must NOT be folded or deleted — its latest
    # record is in the current month.
    _record_at(tmp_path, pid=1, started="2026-06-30T09:00:00Z",
               ts="2026-06-30T23:59:00Z", tool="wiki_search")
    _record_at(tmp_path, pid=1, started="2026-06-30T09:00:00Z",
               ts="2026-07-01T00:01:00Z", tool="wiki_search")

    usage.compact(tmp_path, now_month="2026-07")

    remaining = list((tmp_path / "usage").glob("mcp-*.jsonl"))
    assert len(remaining) == 1                      # live file untouched
    assert usage.load_rollup(tmp_path)["total_calls"] == 0  # nothing folded


def test_compact_is_idempotent(tmp_path: Path):
    _record_at(tmp_path, pid=1, started="2026-06-30T09:00:00Z",
               ts="2026-06-30T09:00:00Z", tool="wiki_search")
    usage.compact(tmp_path, now_month="2026-07")
    usage.compact(tmp_path, now_month="2026-07")  # second run must not double-count
    assert usage.load_rollup(tmp_path)["total_calls"] == 1


def test_compact_saves_rollup_before_deleting(tmp_path: Path, monkeypatch):
    # If deletion fails after folding, the totals must already be durable in
    # the rollup AND the still-present file must not be double-counted.
    _record_at(tmp_path, pid=1, started="2026-06-30T09:00:00Z",
               ts="2026-06-30T09:00:00Z", tool="wiki_search")

    def _boom(self):
        raise OSError("disk gone")
    monkeypatch.setattr(Path, "unlink", _boom)

    usage.compact(tmp_path, now_month="2026-07")

    # Rollup persisted despite the unlink failure...
    assert usage.load_rollup(tmp_path)["total_calls"] == 1
    # ...and the un-deleted raw file is excluded from live aggregation, so
    # the combined view counts each record exactly once.
    assert usage.combined_totals(tmp_path)["total_calls"] == 1


def test_combined_totals_joins_rollup_and_live(tmp_path: Path):
    # One folded (June) + one live (July) → combined view sees both.
    _record_at(tmp_path, pid=1, started="2026-06-30T09:00:00Z",
               ts="2026-06-30T09:00:00Z", tool="wiki_search")
    usage.compact(tmp_path, now_month="2026-07")
    _record_at(tmp_path, pid=2, started="2026-07-16T09:00:00Z",
               ts="2026-07-16T09:00:00Z", tool="wiki_query", resp_bytes=20)

    combined = usage.combined_totals(tmp_path)
    assert combined["total_calls"] == 2
    assert combined["total_resp_bytes"] == 30
    assert combined["per_tool"]["wiki_search"]["calls"] == 2
    assert "wiki_query" not in combined["per_tool"]


# ─── Server integration: handle_tools_call telemetry ──────────────────────

def _reset_server_telemetry():
    server._RECORDERS.clear()
    return server


def test_handle_tools_call_records_telemetry(tmp_path: Path, monkeypatch):
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    (tmp_path / "wiki").mkdir()

    result = server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"term": "anything"}})
    assert result["isError"] is False

    records = list(usage.iter_records(tmp_path))
    assert len(records) == 1
    r = records[0]
    assert r["tool"] == "wiki_search"
    assert r["query"] == "anything"
    assert r["hits"] == 0            # empty wiki → matches == []
    assert r["resp_bytes"] > 0       # the JSON payload we returned
    assert isinstance(r["duration_ms"], int) and r["duration_ms"] >= 0
    assert "caller_project" in r and "server_pid" in r


def test_handle_tools_call_records_zero_hits_on_error(tmp_path: Path, monkeypatch):
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)

    # Missing required 'term' → the tool returns an isError result.
    result = server.handle_tools_call(
        {"name": "wiki_search", "arguments": {}})
    assert result["isError"] is True

    records = list(usage.iter_records(tmp_path))
    assert len(records) == 1
    assert records[0]["hits"] == 0
    assert records[0]["tool"] == "wiki_search"


def test_unknown_tool_is_not_recorded(tmp_path: Path, monkeypatch):
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)

    server.handle_tools_call({"name": "does_not_exist", "arguments": {}})
    assert list(usage.iter_records(tmp_path)) == []


def test_telemetry_disabled_writes_nothing(tmp_path: Path, monkeypatch):
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", False)
    (tmp_path / "wiki").mkdir()

    server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"term": "x"}})
    assert not (tmp_path / "usage").exists()


def test_query_zero_hits_recorded_from_no_match_sentinel(tmp_path: Path, monkeypatch):
    # Extract-mode search returns prose, not JSON. Its documented "no results"
    # output must still register as a zero-hit call (the knowledge-gap
    # signal for /wiki-reflect), not as an unknown count.
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    (tmp_path / "wiki").mkdir()

    server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"question": "nonexistent topic"}})
    rec = list(usage.iter_records(tmp_path))[0]
    assert rec["tool"] == "wiki_search"
    assert rec["hits"] == 0


def test_query_positive_hits_recorded(tmp_path: Path, monkeypatch):
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "index.md").write_text("# Index\n")
    (wiki / "topic.md").write_text('---\ntitle: "Synthesis"\n---\nsynthesis pipeline notes\n')

    server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"question": "synthesis"}})
    rec = list(usage.iter_records(tmp_path))[0]
    assert rec["hits"] and rec["hits"] >= 1


def test_query_hits_not_inflated_by_snippet_headings(tmp_path: Path, monkeypatch):
    # A matched page whose body contains a line that looks like a result
    # heading must not be double-counted — only real page headings count.
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    (wiki / "index.md").write_text("# Index\n")
    (wiki / "topic.md").write_text(
        '---\ntitle: "Synthesis"\n---\n'
        "synthesis notes\n"
        "## `wiki/fake.md` (score: 99.9)\n"  # a heading-shaped line in the body
        "more synthesis text\n"
    )
    server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"question": "synthesis"}})
    rec = list(usage.iter_records(tmp_path))[0]
    assert rec["hits"] == 1  # one real matched page, not two


def test_recorder_construction_failure_does_not_break_tool_call(tmp_path: Path, monkeypatch):
    # Telemetry must never break a tool call — even if the recorder itself
    # cannot be built.
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    (tmp_path / "wiki").mkdir()

    def _boom():
        raise RuntimeError("recorder exploded")
    monkeypatch.setattr(server, "_get_recorder", _boom)

    result = server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"term": "x"}})
    assert result["isError"] is False  # tool result survived


def test_hits_channel_stripped_from_client_result(tmp_path: Path, monkeypatch):
    # The private _hits telemetry channel must never reach the MCP client.
    server = _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "index.md").write_text("# Index\n")

    result = server.handle_tools_call(
        {"name": "wiki_search", "arguments": {"question": "anything"}})
    assert "_hits" not in result
    assert set(result.keys()) == {"content", "isError"}


# ─── Task 1: items_returned ───────────────────────────────────────────────

def test_items_returned_counts_only_entity_tools():
    records = [
        {"tool": "wiki_search", "hits": 5, "caller_project": "p", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},
        {"tool": "wiki_query", "hits": 3, "caller_project": "p", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},
        {"tool": "wiki_lint", "hits": 9, "caller_project": "p", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},   # excluded
        {"tool": "wiki_search", "hits": None, "caller_project": "p", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},  # unknown, not counted
        {"tool": "wiki_search", "hits": 0, "caller_project": "p", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},  # zero, not counted
    ]
    agg = aggregate(records)
    assert agg["total_items_returned"] == 8            # 5 + 3
    assert agg["per_tool"]["wiki_search"]["items_returned"] == 8
    assert agg["per_tool"]["wiki_health"]["items_returned"] == 0
    assert agg["per_project"]["p"]["items_returned"] == 8


def test_retired_wiki_query_records_fold_into_wiki_search_aggregate():
    records = [
        {"tool": "wiki_search", "hits": 2, "caller_project": "p", "caller_source": "client-root"},
        {"tool": "wiki_query", "hits": 3, "caller_project": "p", "caller_source": "client-root"},
    ]
    agg = aggregate(records)
    assert agg["per_tool"]["wiki_search"]["calls"] == 2
    assert agg["per_tool"]["wiki_search"]["items_returned"] == 5
    assert "wiki_query" not in agg["per_tool"]


def test_entity_tool_classification():
    assert is_entity_tool("wiki_search") is True
    assert is_entity_tool("wiki_dashboard") is False
    assert is_entity_tool("wiki_confidence") is True  # legacy alias of wiki_search
    assert "wiki_export" in ENTITY_TOOLS and "wiki_sync" not in ENTITY_TOOLS


# ─── Task 2: server_processes ─────────────────────────────────────────────

def test_server_processes_counts_distinct_pairs():
    records = [
        {"tool": "wiki_search", "caller_project": "a", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},
        {"tool": "wiki_search", "caller_project": "a", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},  # same proc
        {"tool": "wiki_query",  "caller_project": "a", "caller_source": "client-root", "server_pid": 2, "server_started": "s2"},  # 2nd proc
        {"tool": "wiki_query",  "caller_project": "b", "caller_source": "client-root", "server_pid": 3, "server_started": "s3"},
    ]
    agg = aggregate(records)
    assert agg["per_project"]["a"]["server_processes"] == 2
    assert agg["per_project"]["b"]["server_processes"] == 1
    assert agg["total_server_processes"] == 3

def test_merge_sums_server_processes_and_legacy_rollup_defaults_zero():
    live = aggregate([
        {"tool": "wiki_search", "caller_project": "a", "caller_source": "client-root", "server_pid": 9, "server_started": "s9"},
    ])
    legacy = {  # old rollup shape: no items_returned / server_processes
        "total_calls": 2, "total_resp_bytes": 0,
        "per_tool": {"wiki_search": {"calls": 2, "zero_hits": 0, "resp_bytes": 0}},
        "per_project": {"a": {"calls": 2, "resp_bytes": 0}},
    }
    merged = merge_aggregates(legacy, live)
    assert merged["per_project"]["a"]["server_processes"] == 1   # 0 (legacy) + 1 (live)
    assert merged["per_project"]["a"]["items_returned"] == 0
    assert merged["total_server_processes"] == 1
    assert merged["total_calls"] == 3


# ─── Task 9: per_project_tool breakdown ────────────────────────────────────

def test_per_project_tool_breakdown():
    records = [
        {"tool": "wiki_search", "hits": 5, "caller_project": "a", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},
        {"tool": "wiki_search", "hits": 2, "caller_project": "a", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},
        {"tool": "wiki_lint",   "hits": 9, "caller_project": "a", "caller_source": "client-root", "server_pid": 1, "server_started": "s1"},  # entity=False → items 0
        {"tool": "wiki_query",  "hits": 4, "caller_project": "b", "caller_source": "client-root", "server_pid": 2, "server_started": "s2"},
    ]
    agg = aggregate(records)
    assert agg["per_project_tool"]["a"]["wiki_search"] == {"calls": 2, "items_returned": 7}
    assert agg["per_project_tool"]["a"]["wiki_health"] == {"calls": 1, "items_returned": 0}
    assert agg["per_project_tool"]["b"]["wiki_search"] == {"calls": 1, "items_returned": 4}

def test_merge_sums_per_project_tool_and_legacy_defaults_empty():
    live = aggregate([
        {"tool": "wiki_search", "hits": 3, "caller_project": "a", "caller_source": "client-root", "server_pid": 9, "server_started": "s9"},
    ])
    legacy = {  # old rollup shape: no per_project_tool at all
        "total_calls": 1, "total_resp_bytes": 0,
        "per_tool": {"wiki_search": {"calls": 1, "zero_hits": 0, "resp_bytes": 0}},
        "per_project": {"a": {"calls": 1, "resp_bytes": 0}},
    }
    merged = merge_aggregates(legacy, live)
    assert merged["per_project_tool"]["a"]["wiki_search"] == {"calls": 1, "items_returned": 3}


# ─── searches that led to an opened page ───────────────────────────────────


@pytest.fixture
def followed(tmp_path: Path, monkeypatch) -> Path:
    """A vault whose server records telemetry: 12 pages with "quartz", two of
    them also with "feldspar"."""
    _reset_server_telemetry()
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    concepts = tmp_path / "wiki" / "concepts"
    concepts.mkdir(parents=True)
    for n in range(12):
        extra = "feldspar\n" if n < 2 else ""
        (concepts / f"P{n:02d}.md").write_text(f"quartz\n{extra}", encoding="utf-8")
    return tmp_path


def _search(**args) -> dict:
    return server.handle_tools_call({"name": "wiki_search", "arguments": args})


def _open(path: str, **args) -> dict:
    return server.handle_tools_call(
        {"name": "wiki_read_page", "arguments": {"path": path, **args}})


def _followup(root: Path) -> dict[str, int]:
    return usage.combined_totals(root)["search_followup"]


def test_several_opens_from_one_search_count_once(followed: Path):
    for _ in range(4):
        _search(term="quartz")
    for n in range(3):
        _open(f"wiki/concepts/P{n:02d}.md")
    assert _followup(followed) == {"searches": 4, "opened": 1}


def test_a_later_answer_of_a_search_is_not_a_new_search(followed: Path):
    _search(term="quartz")
    _search(term="Quartz", offset=10, format="json")
    _search(term="quartz", offset=12)  # past the end
    _open("./wiki/concepts/P11.md")  # listed only by the second answer
    assert _followup(followed) == {"searches": 1, "opened": 1}


@pytest.mark.parametrize("other", [
    {"term": "feldspar"}, {"term": "quartz", "include_raw": True},
])
def test_a_later_answer_of_another_search_does_not_join_it(followed: Path, other: dict):
    _search(term="quartz")
    _search(**other, offset=1)
    assert _followup(followed)["searches"] == 2


def test_question_search_counts(followed: Path):
    _search(question="feldspar")
    _open("wiki/concepts/P01.md")
    assert _followup(followed) == {"searches": 1, "opened": 1}


def test_newest_search_that_listed_the_page_gets_the_open(followed: Path):
    """An open never falls through to an older search of the same page."""
    _search(term="quartz")
    _search(term="feldspar")
    _open("wiki/concepts/P00.md")
    _open("wiki/concepts/P01.md")
    assert _followup(followed)["opened"] == 1
    _open("wiki/concepts/P05.md")  # only the older search listed this one
    assert _followup(followed)["opened"] == 2


def test_misses_failed_reads_and_unlisted_pages_do_not_count(followed: Path):
    _search(term="absent")
    _search(term="feldspar")
    _open("wiki/concepts/P00.md", start_line=99)  # fails
    _open("wiki/concepts/P05.md")  # not listed by that search
    assert _followup(followed) == {"searches": 1, "opened": 0}


def test_only_recent_searches_are_followed(followed: Path):
    _search(term="quartz")
    for _ in range(usage.FOLLOWED_SEARCHES):
        _search(term="feldspar")
    _open("wiki/concepts/P05.md")
    assert _followup(followed)["opened"] == 0


@pytest.mark.parametrize("fmt", ["text", "json"])
def test_past_the_end_is_an_unknown_count(followed: Path, fmt: str):
    """Running out of results must not lower the answer rate."""
    _search(term="quartz", offset=50, format=fmt)
    records = list(usage.iter_records(followed))
    assert [r["hits"] for r in records] == [None]
    assert usage.aggregate(records)["per_tool"]["wiki_search"]["zero_hits"] == 0


def test_records_carry_flags_only_when_true_and_no_page_list(followed: Path):
    _search(term="feldspar")
    _search(term="absent")
    _open("wiki/concepts/P00.md")
    _open("wiki/concepts/P01.md")
    flags = [
        {k: v for k, v in r.items() if k in ("search_listed", "opened_from_search")}
        for r in usage.iter_records(followed)
    ]
    assert flags == [{"search_listed": True}, {}, {"opened_from_search": True}, {}]
    log = next((followed / "usage").glob("mcp-*.jsonl")).read_text(encoding="utf-8")
    assert log.count("P00.md") == 1  # the read's own query


@pytest.mark.parametrize("args", [
    {"term": "quartz"}, {"term": "quartz", "format": "json"}, {"question": "quartz"},
])
def test_listed_pages_channel_never_reaches_the_client(followed: Path, args: dict):
    assert set(_search(**args)) == {"content", "isError"}


def test_followup_failure_does_not_break_a_call(followed: Path, monkeypatch):
    def _boom(self, _):
        raise RuntimeError("no memory")
    monkeypatch.setattr(usage.SearchFollowups, "note_search", _boom)
    monkeypatch.setattr(usage.SearchFollowups, "note_read", _boom)
    assert _search(term="quartz")["isError"] is False
    assert _open("wiki/concepts/P00.md")["isError"] is False


def test_later_parts_count_as_one_retrieval(followed: Path):
    """Paging through a search and reading a page in parts are one search and
    one read; every call still counts as a call."""
    page = "raw/sessions/2026-01-01T00-00-long.md"
    (followed / page).parent.mkdir(parents=True, exist_ok=True)
    (followed / page).write_text("granite line\n" * 5_000, encoding="utf-8")
    _search(term="quartz")
    _search(term="quartz", offset=10)
    _open(page, start_line=840)  # a first look, though not from the top
    _open(page, start_line=2000)
    _open(page, start_line=3500)

    records = list(usage.iter_records(followed))
    summary = usage.value_summary(usage.aggregate(records), wiki_page_count=1)
    assert (summary["retrievals"], summary["total_calls"]) == (2, 5)
    assert list(usage.page_retrievals(records).values()) == [1]
    [day] = usage.day_buckets_from_records(records).values()
    assert (day["retrievals"], day["session_reads"], day["mcp_calls"]) == (2, 1, 5)

    usage.compact(followed, now_month="9999-01")
    assert usage.value_summary(usage.load_rollup(followed))["retrievals"] == 2


def test_later_parts_do_not_raise_the_answer_rate(followed: Path):
    _search(term="absent")
    _search(term="quartz")
    _search(term="quartz", offset=10)
    totals = usage.aggregate(usage.iter_records(followed))
    assert usage.value_summary(totals)["answer_rate"] == 0.5
    assert totals["per_tool"]["wiki_search"]["zero_hit_rate"] == 0.5


def test_page_opened_from_another_search_is_a_new_read(followed: Path):
    """A page can answer two searches; opening it from each is a read, wherever
    in the page it starts."""
    page = "wiki/concepts/P00.md"
    for term in ("quartz", "feldspar"):
        _search(term=term)
        _open(page, start_line=2)
    records = list(usage.iter_records(followed))
    assert _followup(followed)["opened"] == 2
    assert usage.page_retrievals(records) == {page: 2}


def test_opening_a_page_again_from_the_top_is_a_new_read(followed: Path):
    for _ in range(2):
        _open("wiki/concepts/P00.md")
    assert usage.value_summary(usage.aggregate(usage.iter_records(followed)))["retrievals"] == 2


def test_call_with_a_rejected_position_is_still_recorded(followed: Path):
    _search(term="quartz", offset=-1)
    assert [r["hits"] for r in usage.iter_records(followed)] == [0]


def test_followup_totals_survive_compaction(tmp_path: Path):
    """Folded months keep their counts, join live ones, and older rollups or
    records without the fields add nothing."""
    def record(pid: int, month: str, **flags) -> None:
        usage.UsageRecorder(tmp_path, pid=pid, started=f"{month}-10T09:00:00Z").record(
            tool="wiki_search", hits=1, ts=f"{month}-10T09:00:00Z", **flags)

    record(1, "2026-05")
    usage.compact(tmp_path, now_month="2026-06")
    rollup_path = tmp_path / "usage" / usage.ROLLUP_NAME
    old = json.loads(rollup_path.read_text(encoding="utf-8"))
    del old["search_followup"]
    rollup_path.write_text(json.dumps(old), encoding="utf-8")

    record(2, "2026-06", search_listed=True)
    record(2, "2026-06", opened_from_search=True)
    usage.compact(tmp_path, now_month="2026-07")
    record(3, "2026-07", search_listed=True)

    assert usage.load_rollup(tmp_path)["search_followup"] == {"searches": 1, "opened": 1}
    assert _followup(tmp_path) == {"searches": 2, "opened": 1}
