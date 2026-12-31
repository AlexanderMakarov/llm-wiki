"""Wiring for Cursor usage map, usage store upsert, migrate, coverage (#325).

# @spec: 328-cursor-cli-token-usage
# @spec: 458-tokens-per-agent
# @spec: 483-cursor-usage-sync
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections import Counter
from html import unescape
from pathlib import Path

import pytest

import llmwiki.session_tokens_usage as stu
from llmwiki import cursor_usage_api, cursor_usage_ledger
from llmwiki._frontmatter import parse_frontmatter
from llmwiki.adapters import REGISTRY, discover_all
from llmwiki.adapters.contrib.cursor_cli import CursorCliAdapter
from llmwiki.build import page_foot
from llmwiki.config_schedule import bind_vault
from llmwiki.convert import convert_all
from llmwiki.cursor_token_events import append_hook_event
from llmwiki.cursor_usage_cache import cursor_usage_read_scope
from llmwiki.migrate_session_tokens import _adapter_name_from_meta, print_report, run_migration
from llmwiki.render.js import JS
from llmwiki.session_tokens_usage import (
    load_session_tokens,
    upsert_session_tokens,
)
from llmwiki.state_store import mtime_to_iso
from llmwiki.viz_tokens import (
    TOKEN_COVERAGE_OTHER_AGENTS_LINE,
    TOKEN_THROUGHPUT_HINT_LINE,
    format_token_coverage_measured_known,
    parse_token_totals,
    render_site_token_stats,
    render_token_coverage_hint,
)
from tests.test_cursor_cli_exclude_headless import _make_cursor_store

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not on PATH")


def test_cursor_normalize_attaches_mapped_usage():
    adapter = CursorCliAdapter({})
    records = [
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {
                "input_tokens": 100,
                "output_tokens": 10,
                "cache_read_tokens": 40,
                "cache_write_tokens": 20,
            },
        }
    ]
    out = adapter.normalize_records(records)
    assert len(out) == 1
    usage = out[0]["message"]["usage"]
    assert usage["input_tokens"] == 40
    assert usage["cache_creation_input_tokens"] == 20
    assert usage["cache_read_input_tokens"] == 40
    assert usage["output_tokens"] == 10


def test_cursor_normalize_rejects_occupancy_only():
    adapter = CursorCliAdapter({})
    records = [
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {"used_tokens": 12000, "max_tokens": 300000},
        }
    ]
    out = adapter.normalize_records(records)
    assert len(out) == 1
    assert "usage" not in out[0]["message"]


# @layer: unit
@pytest.mark.parametrize("source", ["hook", "ledger", "api"])
@pytest.mark.parametrize("has_usage", [True, False])
def test_cursor_usage_lookup_retries_transient_read_failure(tmp_path, monkeypatch, source, has_usage):  # @regression
    """A transient read error leaves the next lookup free to cache the successfully read source."""
    log = tmp_path / "events.jsonl"
    monkeypatch.setenv("LLMWIKI_CURSOR_TOKEN_EVENTS", str(log))
    monkeypatch.setattr(cursor_usage_api, "_ACTIVE_VAULT", tmp_path)
    cid = "cursor-conversation"
    if source == "hook":
        path = log
        if has_usage:
            assert append_hook_event({"conversation_id": cid, "input_tokens": 10}, path=log)
        else:
            log.write_text("", encoding="utf-8")
    else:
        cache = cursor_usage_api if source == "api" else cursor_usage_ledger
        path = cache.cache_path(tmp_path)
        row = {"totals": {"input": 10}, "events": [{"tokenUsage": {"inputTokens": 10}}]}
        cache.save_cache(tmp_path, {"by_conversation": {cid: row} if has_usage else {}})

    attempts = 0
    read_text = Path.read_text

    def fail_first_read(target, *args, **kwargs):
        nonlocal attempts
        if target == path:
            attempts += 1
            if attempts == 1:
                raise OSError("temporary read error")
        return read_text(target, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_first_read)
    adapter = CursorCliAdapter({})
    records = [{"type": "cursor_cli_meta", "sessionId": cid}]
    expected = [10] if has_usage else []

    with cursor_usage_read_scope():
        assert adapter.normalize_records(records) == records
        for _ in range(2):
            normalized = adapter.normalize_records(records)
            assert [
                row["message"]["usage"]["input_tokens"]
                for row in normalized
                if row["type"] == "assistant"
            ] == expected
        assert attempts == 2


@pytest.fixture
def cursor_usage_sync(tmp_path, monkeypatch, settings_sandbox):
    vault = tmp_path / "vault"
    log = tmp_path / "cursor-events.jsonl"
    config = settings_sandbox.write_operator({"cursor_usage_api": "off"})
    monkeypatch.setenv("LLMWIKI_CURSOR_TOKEN_EVENTS", str(log))
    monkeypatch.setattr(cursor_usage_api, "_ACTIVE_VAULT", None)
    bind_vault(vault)
    discover_all()

    def sync():
        return convert_all(
            adapters=["cursor_cli"],
            out_dir=vault / "raw" / "sessions",
            state_file=vault / "llmwiki-state.json",
            config_file=config,
            include_current=True,
            fail_on_errors=True,
        )

    return vault, log, sync


def _seed_cursor_usage_session(home: Path, index: int, *, native_usage: bool = False) -> str:
    cid = f"{index:08x}-0000-0000-0000-000000000001"
    chat = home / ".cursor" / "chats" / "workspace" / cid
    chat.mkdir(parents=True)
    messages = None
    if native_usage:
        messages = [
            {"role": "user", "content": "Synthetic question"},
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "Synthetic answer"}],
                "usage": {"input_tokens": 4, "output_tokens": 1},
            },
        ]
    _make_cursor_store(chat / "store.db", messages, store_meta={"createdAt": 1_776_333_600_000})
    return cid


# @layer: integration
@pytest.mark.parametrize("session_count", [5, 12])
def test_sync_reads_cursor_usage_once_per_source(
    session_count, cursor_usage_sync, settings_sandbox, monkeypatch, capsys
):  # @regression
    """Sync reads each stable source once while preserving token totals and coverage."""
    vault, log, sync = cursor_usage_sync
    cids = [
        _seed_cursor_usage_session(settings_sandbox.home, i, native_usage=i == 3)
        for i in range(session_count)
    ]
    for cid in (cids[0], cids[3]):
        assert append_hook_event({"conversation_id": cid, "input_tokens": 10, "output_tokens": 1}, path=log)
    cursor_usage_ledger.save_cache(vault, {
        "by_conversation": {cid: {"totals": {"input": 20, "output": 2}} for cid in cids[:2]},
    })
    cursor_usage_api.save_cache(vault, {
        "by_conversation": {
            cid: {
                "events": [{"tokenUsage": {"inputTokens": 30, "outputTokens": 3}}],
                "totals": {"input": 30, "output": 3},
            }
            for cid in cids[:3]
        },
    })

    sources = {log, cursor_usage_ledger.cache_path(vault), cursor_usage_api.cache_path(vault)}
    reads = Counter()
    read_text = Path.read_text

    def count_read(path, *args, **kwargs):
        if path in sources:
            reads[path] += 1
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", count_read)
    for converted in (session_count, 0):
        reads.clear()
        assert sync() == 0
        assert f"summary: {converted} converted, {session_count - converted} unchanged," in capsys.readouterr().out
        usage = load_session_tokens(vault)
        assert {cid: row["totals"]["input"] for cid, row in usage["sessions"].items()} == dict(
            zip(cids[:4], (10, 20, 30, 4), strict=True)
        )
        assert usage["totals"] == {"input": 64, "cache_creation": 0, "cache_read": 0, "output": 7, "sum": 71}
        coverage = usage["by_agent"]["cursor_cli"]
        assert (coverage["measured"], coverage["known"]) == (4, 4)
        assert reads == {path: 1 for path in sources}


# @layer: integration
def test_next_sync_updates_cursor_coverage_after_hook_append(
    cursor_usage_sync, settings_sandbox, capsys
):  # @regression
    """A later sync picks up new usage for a conversation whose transcript did not change."""
    vault, log, sync = cursor_usage_sync
    measured = _seed_cursor_usage_session(settings_sandbox.home, 1)
    cid = _seed_cursor_usage_session(settings_sandbox.home, 2)
    assert append_hook_event({"conversation_id": measured, "input_tokens": 5}, path=log)
    assert sync() == 0
    assert "summary: 2 converted, 0 unchanged," in capsys.readouterr().out
    before = load_session_tokens(vault)
    assert before["by_agent"]["cursor_cli"]["known"] == 1

    assert append_hook_event({"conversation_id": cid, "input_tokens": 10}, path=log)
    assert sync() == 0
    assert "summary: 0 converted, 2 unchanged," in capsys.readouterr().out
    after = load_session_tokens(vault)
    coverage = after["by_agent"]["cursor_cli"]
    assert (coverage["measured"], coverage["known"]) == (1, 2)
    assert after["totals"] == before["totals"]


def test_adapter_name_from_meta_maps_cursor_cli_tag():
    discover_all()
    assert _adapter_name_from_meta({"tags": ["cursor-cli", "session-transcript"]}) == (
        "cursor_cli"
    )
    assert _adapter_name_from_meta({"tags": ["claude-code", "session-transcript"]}) == (
        "claude_code"
    )
    assert _adapter_name_from_meta({"tags": ["codex-cli", "session-transcript"]}) == (
        "codex_cli"
    )


def test_migrate_from_raw_frontmatter_fills_usage_file(tmp_path: Path, monkeypatch):
    vault = tmp_path / "vault"
    sessions = vault / "raw" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "2026-04-01T10-00-demo-s1.md").write_text(
        "---\n"
        'title: "Demo"\n'
        "type: source\n"
        "tags: [claude-code, session-transcript]\n"
        "date: 2026-04-01\n"
        "sessionId: sess-migrate-1\n"
        "ended: 2026-04-01T12:00:00+00:00\n"
        'token_totals: {"input": 10, "cache_creation": 0, "cache_read": 5, "output": 2}\n'
        "---\n\n# Demo\n",
        encoding="utf-8",
    )
    (sessions / "2026-04-02T10-00-cursor-s2.md").write_text(
        "---\n"
        'title: "Cursor demo"\n'
        "type: source\n"
        "tags: [cursor-cli, session-transcript]\n"
        "date: 2026-04-02\n"
        "sessionId: sess-migrate-cursor\n"
        "ended: 2026-04-02T12:00:00+00:00\n"
        'token_totals: {"input": 7, "cache_creation": 0, "cache_read": 0, "output": 3}\n'
        "---\n\n# Cursor demo\n",
        encoding="utf-8",
    )
    (sessions / "2026-04-03T10-00-empty-s3.md").write_text(
        "---\n"
        'title: "Empty"\n'
        "type: source\n"
        "tags: [claude-code, session-transcript]\n"
        "date: 2026-04-03\n"
        "sessionId: sess-migrate-empty\n"
        "ended: 2026-04-03T12:00:00+00:00\n"
        'token_totals: {"input": 0, "cache_creation": 0, "cache_read": 0, "output": 0}\n'
        "model: <synthetic>\n"
        "tool_calls: 0\n"
        "---\n\n# Empty\n",
        encoding="utf-8",
    )
    # Do not re-read the developer's real agent stores during unit tests.
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._backfill_capable_adapter",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._coverage_from_origins_and_raw",
        lambda sessions_dir, config, usage_data: (
            {"claude_code": 2, "cursor_cli": 1},
            {"cursor_cli": "2026-04-02"},
        ),
    )
    report = run_migration(vault=vault, dry_run=False)
    assert report["errors"] == 0
    assert report["raw_upserts"] == 2
    assert report["raw_skipped_empty"] == 1
    data = load_session_tokens(vault)
    assert data["sessions"]["sess-migrate-1"]["totals"]["input"] == 10
    assert data["sessions"]["sess-migrate-1"]["agent"] == "claude_code"
    assert data["sessions"]["sess-migrate-cursor"]["agent"] == "cursor_cli"
    assert "sess-migrate-empty" not in data["sessions"]
    assert data["by_agent"]["cursor_cli"]["known"] == 1
    assert data["by_agent"]["cursor_cli"]["measured"] == 1
    assert data["by_agent"]["cursor_cli"]["since"] == "2026-04-02"
    assert data["by_agent"]["claude_code"]["known"] == 2
    assert data["by_agent"]["claude_code"]["measured"] == 1
    assert data["totals"]["sum"] == 27


def test_migrate_raw_keeps_pre_lookback_sessions_with_usage(tmp_path: Path, monkeypatch):
    """Tokens metrics-without-raw: nonempty totals stay known despite filters.since."""
    vault = tmp_path / "vault"
    sessions = vault / "raw" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "old.md").write_text(
        "---\n"
        "tags: [claude-code, session-transcript]\n"
        "sessionId: old-sess\n"
        "started: 2026-01-01T00:00:00+00:00\n"
        'token_totals: {"input": 9, "cache_creation": 0, "cache_read": 0, "output": 1}\n'
        "---\n\n# old\n",
        encoding="utf-8",
    )
    (sessions / "new.md").write_text(
        "---\n"
        "tags: [claude-code, session-transcript]\n"
        "sessionId: new-sess\n"
        "started: 2026-07-01T00:00:00+00:00\n"
        'token_totals: {"input": 4, "cache_creation": 0, "cache_read": 0, "output": 1}\n'
        "---\n\n# new\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._backfill_capable_adapter",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._coverage_from_origins_and_raw",
        lambda sessions_dir, config, usage_data: ({"claude_code": 2}, {}),
    )
    report = run_migration(
        vault=vault,
        dry_run=False,
        config={"filters": {"since": "2026-06-01"}},
    )
    assert report["raw_upserts"] == 2
    assert "raw_skipped_filter" not in report or report.get("raw_skipped_filter", 0) == 0
    data = load_session_tokens(vault)
    assert "new-sess" in data["sessions"]
    assert "old-sess" in data["sessions"]


def test_migrate_origin_skips_empty_totals(tmp_path: Path, monkeypatch):
    """B1: origin re-read must not upsert all-zero stubs into known."""
    vault = tmp_path / "vault"
    sessions = vault / "raw" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "empty.md").write_text(
        "---\n"
        "tags: [cursor-cli, session-transcript]\n"
        "sessionId: empty-origin-sess\n"
        "ended: 2026-04-01T12:00:00+00:00\n"
        'token_totals: {"input": 0, "cache_creation": 0, "cache_read": 0, "output": 0}\n'
        "---\n\n# empty\n",
        encoding="utf-8",
    )
    origin = tmp_path / "store.db"
    origin.write_bytes(b"")

    class _EmptyAdapter:
        def __init__(self, config=None):
            del config

        def discover_sessions(self):
            return [origin]

        def load_records(self, path):
            del path
            return [
                {
                    "type": "cursor_cli_meta",
                    "sessionId": "empty-origin-sess",
                    "timestamp": "2026-04-01T12:00:00.000Z",
                },
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": [{"type": "text", "text": "yo"}]},
            ]

        def normalize_records(self, records):
            return [
                r
                if r.get("type") == "cursor_cli_meta"
                else {
                    "type": "assistant" if r.get("role") == "assistant" else "user",
                    "message": {"role": r.get("role"), "content": r.get("content") or []},
                }
                for r in records
            ]

    # Only exercise cursor_cli origin path.
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens.REGISTRY",
        {"cursor_cli": _EmptyAdapter},
    )
    report = run_migration(vault=vault, dry_run=False, config={})
    assert report["raw_skipped_empty"] == 1
    assert report["origin_skipped_empty"] >= 1
    assert report["origin_upserts"] == 0
    data = load_session_tokens(vault)
    assert "empty-origin-sess" not in data.get("sessions", {})


def test_run_migration_invokes_discover_all(tmp_path: Path, monkeypatch):
    vault = tmp_path / "vault"
    (vault / "raw" / "sessions").mkdir(parents=True)
    called: list[bool] = []

    def _spy() -> None:
        called.append(True)
        discover_all()

    monkeypatch.setattr("llmwiki.migrate_session_tokens.discover_all", _spy)
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._backfill_capable_adapter",
        lambda *args, **kwargs: None,
    )
    run_migration(vault=vault, dry_run=True)
    assert called == [True]


def test_coverage_hint_includes_measured_known_lines():
    """Measured agent hint lines include compact amount, share, and session coverage."""
    by_agent = {
        "claude_code": {"measured": 2, "known": 3, "totals": {"sum": 8_200}},
        "cursor_cli": {
            "measured": 2,
            "known": 1234,
            "totals": {"sum": 1_800},
            "since": "2026-10-15",
        },
    }
    lines = format_token_coverage_measured_known(by_agent, headline_sum=10_000)
    assert lines == [
        "- Claude Code: 8.2K tokens (82%), 2/3 sessions",
        "- Cursor CLI: 1.8K tokens (18%), 2/1234 sessions (since 2026/10/15)",
    ]
    html = render_token_coverage_hint(
        "tok",
        by_agent=by_agent,
        headline_sum=10_000,
        extra_lines=(TOKEN_THROUGHPUT_HINT_LINE,),
    )
    assert "Measured on sessions" in html
    assert "- Claude Code: 8.2K tokens (82%), 2/3 sessions" in html
    assert "- Cursor CLI: 1.8K tokens (18%), 2/1234 sessions (since 2026/10/15)" in html
    assert "with measured token usage" not in html
    # Short panel when measured rows exist — not the long agent encyclopedia.
    assert "included when usage fields are present" not in html
    assert TOKEN_COVERAGE_OTHER_AGENTS_LINE in html
    assert TOKEN_THROUGHPUT_HINT_LINE in html


def test_site_stats_prefer_usage_file_totals(tmp_path: Path):
    vault = tmp_path / "vault"
    upsert_session_tokens(
        vault,
        session_key="a1",
        agent="cursor_cli",
        totals={"input": 100, "cache_creation": 0, "cache_read": 0, "output": 50},
        fingerprint="t1",
        last_activity="2026-04-02T00:00:00Z",
        in_raw=True,
    )
    usage = load_session_tokens(vault)
    # Frontmatter metas disagree on purpose — usage file should win headline.
    metas = {"proj": [{"token_totals": '{"input": 1, "output": 1}'}]}
    html = render_site_token_stats(metas, session_tokens_usage=usage)
    assert "150" in html or "150" in json.dumps(usage["totals"])
    assert "Tokens" in html
    assert 'data-llmwiki-tokens-card' in html


def test_page_foot_loads_session_tokens_sidecar():
    """Analytics (and all pages) load the slim sidecar like llmwiki-state.js."""
    html = page_foot(js_prefix="")
    assert 'src="session-tokens.js"' in html
    nested = page_foot(js_prefix="../")
    assert 'src="../session-tokens.js"' in nested


def test_viewer_js_refreshes_tokens_from_sidecar():
    """The viewer rewrites the Tokens card from the session-tokens sidecar."""
    assert "LLMWIKI_SESSION_TOKENS" in JS
    assert "[data-llmwiki-tokens-card]" in JS
    assert "refreshTokensFromSidecar" in JS


def _tokens_refresh_iife() -> str:
    """The sidecar Tokens refresh IIFE from the emitted viewer script."""
    start = JS.index("var OTHER_LINE =")
    fn_start = JS.rfind("(function () {", 0, start)
    end = JS.index("})();", start)
    return JS[fn_start : end + len("})();")]


@needs_node
def test_viewer_refresh_rewrites_hint_with_amounts_and_throughput(tmp_path: Path):
    """After the Tokens card refreshes from the sidecar, the hint matches the built hint line for line."""
    usage = {
        "totals": {"sum": 10_000},
        "by_agent": {
            "claude_code": {"measured": 2, "known": 3, "totals": {"sum": 1_800}},
            "cursor_cli": {
                "measured": 2,
                "known": 1234,
                "totals": {"sum": 8_200},
                "since": "2026-10-15",
            },
        },
    }
    script = tmp_path / "refresh-tokens.js"
    script.write_text(
        "\n".join(
            [
                "var hintBtn = { attrs: {}, setAttribute: function (k, v) { this.attrs[k] = String(v); } };",
                "var valueEl = { textContent: '' };",
                "var subEl = { textContent: '' };",
                "var card = {",
                "  querySelector: function (sel) {",
                "    if (sel.indexOf('token-stat-value') >= 0) return valueEl;",
                "    if (sel.indexOf('token-stat-sub') >= 0) return subEl;",
                "    if (sel.indexOf('metric-tokens-coverage') >= 0) return hintBtn;",
                "    return null;",
                "  }",
                "};",
                "var document = {",
                "  querySelector: function (sel) {",
                "    return sel === '[data-llmwiki-tokens-card]' ? card : null;",
                "  },",
                "  addEventListener: function (name, fn) { if (name === 'DOMContentLoaded') fn(); }",
                "};",
                "var window = { LLMWIKI_SESSION_TOKENS: " + json.dumps(usage) + " };",
                _tokens_refresh_iife(),
                "console.log(JSON.stringify({hint: hintBtn.attrs['data-hint-html'] || '', value: valueEl.textContent}));",
            ]
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(script)], capture_output=True, text=True, check=True
    )
    payload = json.loads(proc.stdout)
    hint = payload["hint"]
    built = render_site_token_stats({}, session_tokens_usage=usage)
    built_hint = unescape(re.search(r'data-hint-html="([^"]+)"', built).group(1))
    assert payload["value"] == "10.0K"
    assert hint == built_hint
    assert re.findall(r'<span class="token-coverage-line">(.*?)</span>', hint) == [
        "Measured on sessions",
        "- Cursor CLI: 8.2K tokens (82%), 2/1234 sessions (since 2026/10/15)",
        "- Claude Code: 1.8K tokens (18%), 2/3 sessions",
        TOKEN_COVERAGE_OTHER_AGENTS_LINE,
        TOKEN_THROUGHPUT_HINT_LINE,
    ]


def _write_raw_sessions(sessions: Path, n: int) -> None:
    sessions.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (sessions / f"2026-04-{i + 1:02d}T10-00-perf-s{i}.md").write_text(
            "---\n"
            "tags: [claude-code, session-transcript]\n"
            f"sessionId: perf-sess-{i}\n"
            f"ended: 2026-04-{i + 1:02d}T12:00:00+00:00\n"
            f'token_totals: {{"input": {i + 1}, "cache_creation": 0, "cache_read": 0, "output": 1}}\n'
            "---\n\n# perf\n",
            encoding="utf-8",
        )


def test_migrate_writes_token_store_once(tmp_path: Path, monkeypatch):
    """Whole migrate is one store load + one write, not one rewrite per session."""
    vault = tmp_path / "vault"
    _write_raw_sessions(vault / "raw" / "sessions", 12)
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._backfill_capable_adapter",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._coverage_from_origins_and_raw",
        lambda sessions_dir, config, usage_data: ({}, {}),
    )
    writes: list[int] = []
    real = stu._write_document
    monkeypatch.setattr(
        stu, "_write_document", lambda v, d: (writes.append(1), real(v, d))[1]
    )
    report = run_migration(vault=vault, dry_run=False, config={})
    assert report["raw_upserts"] == 12
    assert len(writes) == 1
    assert len(load_session_tokens(vault)["sessions"]) == 12


def test_migrate_origin_pass_reads_each_raw_page_a_bounded_number_of_times(
    tmp_path: Path, monkeypatch
):
    """Origin re-read joins raw pages through one sessionId index, not a scan per session."""
    n = 10
    vault = tmp_path / "vault"
    sessions = vault / "raw" / "sessions"
    _write_raw_sessions(sessions, n)
    origin = tmp_path / "origin"
    origin.mkdir()
    for i in range(n):
        (origin / f"perf-sess-{i}.jsonl").write_text("{}\n", encoding="utf-8")

    class _FakeOrigin:
        def __init__(self, config):
            pass

        def discover_sessions(self):
            return sorted(origin.glob("*.jsonl"))

        def load_records(self, path):
            return [
                {
                    "type": "assistant",
                    "sessionId": path.stem,
                    "timestamp": "2026-04-01T12:00:00Z",
                    "message": {"usage": {"input_tokens": 50, "output_tokens": 5}},
                }
            ]

        def normalize_records(self, records):
            return records

    monkeypatch.setitem(REGISTRY, "fake_origin", _FakeOrigin)
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._coverage_from_origins_and_raw",
        lambda sessions_dir, config, usage_data: ({}, {}),
    )
    reads: dict[str, int] = {}
    real_read = Path.read_text

    def counting_read(self, *args, **kwargs):
        if self.parent == sessions:
            reads[self.name] = reads.get(self.name, 0) + 1
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting_read)
    report = run_migration(
        vault=vault, dry_run=False, config={}, adapters=["fake_origin"], skip_raw=True
    )
    assert report["origin_upserts"] == n
    assert report["raw_patched"] == n
    # Index build (1) + the matched page's own read (1); a per-session scan
    # re-reads earlier pages for every later session (≈ n reads for the first).
    assert max(reads.values()) <= 3


# ─── repair of inflated totals from origin transcripts (#472) ────────────

_TRUE = {"input": 100, "cache_creation": 0, "cache_read": 0, "output": 10}
_INFLATED = {"input": 300, "cache_creation": 0, "cache_read": 0, "output": 30}


def _transcript(path: Path, sid: str, scale: int = 1) -> Path:
    """One API call written as three content-block records."""
    record = {
        "type": "assistant",
        "sessionId": sid,
        "requestId": "req-1",
        "timestamp": "2026-04-01T12:00:00Z",
        "message": {"usage": {"input_tokens": 100 * scale, "output_tokens": 10 * scale}},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((json.dumps(record) + "\n") * 3, encoding="utf-8")
    return path


def _inflated_page(vault: Path, name: str, sid: str, slug: str, *, subagent: bool = False) -> Path:
    page = vault / "raw" / "sessions" / f"{name}.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(
        "---\n"
        "tags: [claude-code, session-transcript]\n"
        f"sessionId: {sid}\n"
        f"slug: {slug}\n"
        f"is_subagent: {str(subagent).lower()}\n"
        "ended: 2026-04-01T12:00:00+00:00\n"
        f"token_totals: {json.dumps(_INFLATED)}\n"
        "---\n\n# page\n",
        encoding="utf-8",
    )
    os.utime(page, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    return page


def _migrate_claude(monkeypatch, vault: Path, transcripts: list[Path], **kwargs) -> dict:
    """Run migrate over ``transcripts``, discovered in the given order."""
    discover_all()

    class _Origin(REGISTRY["claude_code"]):
        def discover_sessions(self):
            return transcripts

    monkeypatch.setitem(REGISTRY, "claude_code", _Origin)
    monkeypatch.setattr(
        "llmwiki.migrate_session_tokens._coverage_from_origins_and_raw",
        lambda sessions_dir, config, usage_data: ({}, {}),
    )
    return run_migration(vault=vault, config={}, adapters=["claude_code"], **kwargs)


def _store_inflated(vault: Path, sid: str, transcript: Path) -> None:
    """A stored row carrying the current origin fingerprint but inflated totals."""
    upsert_session_tokens(
        vault,
        session_key=sid,
        agent="claude_code",
        totals=_INFLATED,
        fingerprint=mtime_to_iso(transcript.stat().st_mtime),
        last_activity="2026-04-01T12:00:00Z",
    )


def _page_totals(page: Path) -> dict:
    meta, _ = parse_frontmatter(page.read_text(encoding="utf-8"))
    return parse_token_totals(meta)


def _files(vault: Path) -> dict:
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in vault.rglob("*") if p.is_file()}


def test_migrate_repairs_inflated_page_and_store(tmp_path: Path, monkeypatch):
    """Migrate corrects raw pages and stored rows; dry-run predicts it; reruns are no-ops."""
    vault = tmp_path / "vault"
    page = _inflated_page(vault, "main", "sess-raw", "main")
    mtime = page.stat().st_mtime_ns
    transcripts = [
        _transcript(tmp_path / "origin" / f"{sid}.jsonl", sid) for sid in ("sess-raw", "sess-store-only")
    ]
    for transcript in transcripts:
        _store_inflated(vault, transcript.stem, transcript)

    before = _files(vault)
    dry = _migrate_claude(monkeypatch, vault, transcripts, dry_run=True)
    assert _files(vault) == before

    applied = _migrate_claude(monkeypatch, vault, transcripts)
    counts = ("raw_patched", "origin_upserts")
    assert [dry[k] for k in counts] == [applied[k] for k in counts] == [1, 2]
    assert _page_totals(page) == _TRUE
    assert page.stat().st_mtime_ns == mtime
    data = json.loads((vault / "usage" / "session-tokens.json").read_text(encoding="utf-8"))
    assert [data["sessions"][t.stem]["totals"]["input"] for t in transcripts] == [100, 100]
    assert data["totals"]["sum"] == 220

    again = _migrate_claude(monkeypatch, vault, transcripts)
    assert again["raw_patched"] == 0
    assert load_session_tokens(vault)["totals"]["sum"] == 220


def test_migrate_keeps_parent_and_subagent_totals_apart(tmp_path: Path, monkeypatch):
    """Pages sharing a sessionId get their own totals; the stored row is the parent's."""
    vault = tmp_path / "vault"
    # Subagent page sorts first, so it cannot pass as the parent's by accident.
    sub = _inflated_page(vault, "a-sub", "sess-p", "x-subagent-aaaa1111", subagent=True)
    parent = _inflated_page(vault, "b-main", "sess-p", "x")
    # Two transcripts share one short id; two pages claim another.
    twin_page = _inflated_page(vault, "c-twin", "sess-p", "x-subagent-bbbb2222", subagent=True)
    double_pages = [
        _inflated_page(vault, name, "sess-p", "x-subagent-cccc3333", subagent=True)
        for name in ("d-double", "e-double")
    ]
    agents = tmp_path / "origin" / "sess-p" / "subagents"
    transcripts = [
        _transcript(tmp_path / "origin" / "sess-p.jsonl", "sess-p"),
        *(
            _transcript(agents / f"agent-{agent}.jsonl", "sess-p", scale=scale)
            for scale, agent in enumerate(("aaaa1111", "bbbb2222x", "bbbb2222y", "cccc3333"), start=2)
        ),
    ]

    report = _migrate_claude(monkeypatch, vault, transcripts)

    assert report["raw_patched"] == 2
    assert report["raw_ambiguous"] == 3
    assert _page_totals(parent) == _TRUE
    assert _page_totals(sub) == {**_TRUE, "input": 200, "output": 20}
    for page in (twin_page, *double_pages):
        assert _page_totals(page) == _INFLATED
    assert load_session_tokens(vault)["sessions"]["sess-p"]["totals"]["input"] == 100


def test_migrate_keeps_parent_row_when_only_subagent_transcripts_remain(tmp_path: Path, monkeypatch):
    """With the parent transcript gone, its page still owns the stored row."""
    vault = tmp_path / "vault"
    _inflated_page(vault, "a-main", "sess-p", "x")
    sub = _inflated_page(vault, "b-sub", "sess-p", "x-subagent-aaaa1111", subagent=True)
    # Give the subagent page its own totals so the row shows which page won.
    sub.write_text(sub.read_text(encoding="utf-8").replace("300", "900"), encoding="utf-8")
    agent = tmp_path / "origin" / "sess-p" / "subagents" / "agent-aaaa1111.jsonl"

    _migrate_claude(monkeypatch, vault, [_transcript(agent, "sess-p", scale=2)])

    assert _page_totals(sub)["input"] == 200
    assert load_session_tokens(vault)["sessions"]["sess-p"]["totals"]["input"] == 300


def test_migrate_stores_subagent_usage_when_parent_page_has_no_totals(tmp_path: Path, monkeypatch):
    """Without a parent total, the subagent's measured usage is the row."""
    vault = tmp_path / "vault"
    main = _inflated_page(vault, "a-main", "sess-p", "x")
    _inflated_page(vault, "b-sub", "sess-p", "x-subagent-aaaa1111", subagent=True)
    main.write_text(re.sub(r"token_totals:.*\n", "", main.read_text(encoding="utf-8")), encoding="utf-8")
    agent = tmp_path / "origin" / "sess-p" / "subagents" / "agent-aaaa1111.jsonl"

    _migrate_claude(monkeypatch, vault, [_transcript(agent, "sess-p")])

    assert load_session_tokens(vault)["sessions"]["sess-p"]["totals"]["input"] == 100


@pytest.mark.parametrize("stale_row", [False, True], ids=["no-row", "subagent-row"])
def test_migrate_skip_raw_stores_parent_page_totals_for_orphaned_subagents(
    tmp_path: Path, monkeypatch, stale_row
):
    """Without the raw seed, the parent page still supplies the row, not a subagent."""
    vault = tmp_path / "vault"
    _inflated_page(vault, "a-main", "sess-p", "x")
    agents = tmp_path / "origin" / "sess-p" / "subagents"
    transcripts = [
        _transcript(agents / f"agent-{agent}.jsonl", "sess-p", scale=scale)
        for scale, agent in ((5, "aaaa1111"), (7, "bbbb2222"))
    ]
    if stale_row:
        upsert_session_tokens(
            vault,
            session_key="sess-p",
            agent="claude_code",
            totals={**_INFLATED, "input": 1500},
            fingerprint=mtime_to_iso(transcripts[0].stat().st_mtime),
            last_activity="2026-04-01T12:00:00Z",
        )

    _migrate_claude(monkeypatch, vault, transcripts, skip_raw=True)

    assert load_session_tokens(vault)["sessions"]["sess-p"]["totals"]["input"] == 300


def test_migrate_reports_second_main_page_of_one_session(tmp_path: Path, monkeypatch):
    """The first page is corrected; the other keeps its totals and is counted."""
    vault = tmp_path / "vault"
    first, second = (_inflated_page(vault, name, "sess-two", name) for name in ("a", "b"))

    report = _migrate_claude(
        monkeypatch, vault, [_transcript(tmp_path / "origin" / "sess-two.jsonl", "sess-two")]
    )

    assert (report["raw_patched"], report["raw_ambiguous"]) == (1, 1)
    assert (_page_totals(first), _page_totals(second)) == (_TRUE, _INFLATED)


def test_migrate_reports_ambiguous_pages_as_in_raw(tmp_path: Path, monkeypatch, capsys):
    """A subagent claimed by two pages is reported, and its row counts as in raw."""
    vault = tmp_path / "vault"
    for name in ("a", "b"):
        _inflated_page(vault, name, "sess-p", "x-subagent-aaaa1111", subagent=True)
    agent = tmp_path / "origin" / "sess-p" / "subagents" / "agent-aaaa1111.jsonl"

    print_report(_migrate_claude(monkeypatch, vault, [_transcript(agent, "sess-p")]))

    assert "ambiguous transcript match): 2" in capsys.readouterr().out
    row = load_session_tokens(vault)["sessions"]["sess-p"]
    assert (row["in_raw"], row["metrics_only"]) == (True, False)


def test_migrate_leaves_page_alone_when_main_transcripts_share_its_session_id(
    tmp_path: Path, monkeypatch
):
    """No transcript can claim the page, but the stored row still counts as in raw."""
    vault = tmp_path / "vault"
    page = _inflated_page(vault, "main", "sess-dup", "main")
    before = _files(vault)[page]
    transcripts = [
        _transcript(tmp_path / "origin" / f"{name}.jsonl", "sess-dup", scale=scale)
        for scale, name in enumerate(("one", "two"), start=1)
    ]

    report = _migrate_claude(monkeypatch, vault, transcripts)

    assert report["raw_patched"] == 0
    assert _files(vault)[page] == before
    row = load_session_tokens(vault)["sessions"]["sess-dup"]
    assert row["in_raw"] is True
    assert row["metrics_only"] is False
