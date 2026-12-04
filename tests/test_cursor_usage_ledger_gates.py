"""Cursor IDE usage ledger gates, purge and migrate reporting (#404).

The ledger must obey the same ``cursor_ide`` enablement and lookback as the
adapter: no Tokens rows for a disabled adapter, for rows before the lookback,
or for undated rows. ``migrate session-tokens`` purges rows the gates reject
and reports ledger work on ``--dry-run`` without writing.
"""
# @layer: integration
# @spec: 404-cursor-ide-ledger-gates
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from llmwiki import cursor_usage_ledger
from llmwiki.cursor_usage_ledger import (
    FINGERPRINT_PREFIX,
    apply_ledger_totals_to_raw_sessions,
    cache_path,
    ledger_gate,
    purge_ledger_rows,
    sync_cursor_usage_ledger,
)
from llmwiki.migrate_session_tokens import (
    _coverage_from_origins_and_raw,
    print_report,
    run_migration,
)
from llmwiki.session_tokens_usage import load_session_tokens, save_session_tokens
from tests.fixtures_cursor_ide import make_cursor_ide_db

OLD_ID = "11111111-1111-1111-1111-111111111111"
NEW_ID = "22222222-2222-2222-2222-222222222222"
BUCKET_OLD = {"input": 40, "cache_creation": 0, "cache_read": 0, "output": 4}
BUCKET_NEW = {"input": 70, "cache_creation": 0, "cache_read": 0, "output": 7}
DISABLED = {"adapters": {"cursor_ide": {"enabled": False}}}
SINCE_2026 = {"adapters": {"cursor_ide": {"since": "2026-01-01"}}}


def _ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso).replace(tzinfo=UTC).timestamp() * 1000)


@pytest.fixture(autouse=True)
def _hermetic(tmp_path: Path, monkeypatch):
    """No real hook JSONL, no real global state.vscdb, no stale scan memo."""
    monkeypatch.setenv("LLMWIKI_CURSOR_TOKEN_EVENTS", str(tmp_path / "no-events.jsonl"))
    monkeypatch.setattr(
        cursor_usage_ledger, "global_vscdb_path", lambda: tmp_path / "missing.vscdb"
    )
    monkeypatch.setattr(
        cursor_usage_ledger,
        "_volatile",
        {"path": None, "mtime": 0.0, "size": 0, "expires": 0.0, "data": None},
    )


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    (vault / "raw" / "sessions").mkdir(parents=True)
    return vault


def _write_raw(vault: Path, sid: str, started: str | None, totals: dict | None = None) -> Path:
    lines = ["---", "title: T", "type: source", "tags: [cursor-ide]", f"sessionId: {sid}"]
    if started:
        lines.append(f"started: {started}")
    if totals is not None:
        lines.append(f"token_totals: {json.dumps(totals)}")
    path = vault / "raw" / "sessions" / f"{sid}.md"
    path.write_text("\n".join([*lines, "---", "", "# T", ""]), encoding="utf-8")
    return path


def _write_cache(vault: Path, rows: dict[str, dict]) -> None:
    path = cache_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"by_conversation": rows}), encoding="utf-8")


def _two_session_vault(tmp_path: Path) -> Path:
    """One pre-2026 and one 2026 ledger row, both with raw sessions."""
    vault = _vault(tmp_path)
    _write_raw(vault, OLD_ID, "2025-06-01T00:00:00+00:00")
    _write_raw(vault, NEW_ID, "2026-03-01T00:00:00+00:00")
    _write_cache(vault, {OLD_ID: {"totals": BUCKET_OLD}, NEW_ID: {"totals": BUCKET_NEW}})
    return vault


# ── enablement gate ──────────────────────────────────────────────────────


# @regression
def test_ledger_gate_inactive_when_cursor_ide_disabled():
    """An explicitly disabled cursor_ide adapter turns the ledger gate off."""
    assert ledger_gate(DISABLED) == (False, None)
    active, since = ledger_gate(SINCE_2026)
    assert active is True
    assert since == datetime(2026, 1, 1, tzinfo=UTC)


# @regression
def test_apply_writes_nothing_when_cursor_ide_disabled(tmp_path: Path):
    """Disabled cursor_ide: no raw token_totals patch and no session-tokens rows."""
    vault = _two_session_vault(tmp_path)
    before = {p: p.read_text(encoding="utf-8") for p in (vault / "raw" / "sessions").glob("*.md")}

    assert apply_ledger_totals_to_raw_sessions(vault, DISABLED) == (0, 0)

    assert {p: p.read_text(encoding="utf-8") for p in before} == before
    assert load_session_tokens(vault)["sessions"] == {}


# @regression
def test_sync_skips_scan_when_cursor_ide_disabled(tmp_path: Path, monkeypatch):
    """Disabled cursor_ide: sync reports a skip and never writes the ledger cache."""
    db = make_cursor_ide_db(
        tmp_path / "state.vscdb",
        composers=[
            {
                "composer_id": NEW_ID,
                "bubbles": [
                    {
                        "bubble_id": "b1",
                        "type": 2,
                        "text": "x",
                        "token_count": {"inputTokens": 20, "outputTokens": 2},
                    }
                ],
            }
        ],
    )
    monkeypatch.setattr(cursor_usage_ledger, "global_vscdb_path", lambda: db)
    vault = _vault(tmp_path)

    lines = sync_cursor_usage_ledger(vault, DISABLED, force_rescan=True)

    assert lines == ["cursor usage ledger: skipped (cursor_ide adapter disabled)"]
    assert not cache_path(vault).exists()


# ── lookback / undated ───────────────────────────────────────────────────


# @regression
def test_apply_skips_rows_before_cursor_ide_lookback(tmp_path: Path):
    """Only ledger rows dated on/after the cursor_ide lookback are upserted."""
    vault = _two_session_vault(tmp_path)

    patched, upserted = apply_ledger_totals_to_raw_sessions(vault, SINCE_2026)

    assert (patched, upserted) == (1, 1)
    sessions = load_session_tokens(vault)["sessions"]
    assert set(sessions) == {NEW_ID}
    assert sessions[NEW_ID]["agent"] == "cursor_ide"
    assert sessions[NEW_ID]["fingerprint"].startswith(FINGERPRINT_PREFIX)
    old_raw = (vault / "raw" / "sessions" / f"{OLD_ID}.md").read_text(encoding="utf-8")
    assert "token_totals:" not in old_raw


# @regression
def test_apply_skips_undated_rows_even_without_lookback(tmp_path: Path):
    """A ledger row with no raw date and no header timestamp is never treated as current."""
    vault = _vault(tmp_path)
    _write_cache(
        vault,
        {
            OLD_ID: {"totals": BUCKET_OLD},
            NEW_ID: {"totals": BUCKET_NEW, "last_updated_ms": _ms("2026-03-01T00:00:00")},
        },
    )

    assert apply_ledger_totals_to_raw_sessions(vault, {}) == (0, 1)

    sessions = load_session_tokens(vault)["sessions"]
    assert set(sessions) == {NEW_ID}
    assert sessions[NEW_ID]["metrics_only"] is True


# @regression
def test_raw_session_date_qualifies_row_with_undated_header(tmp_path: Path):
    """The raw session's started date counts as activity when the Composer header is undated."""
    vault = _vault(tmp_path)
    _write_raw(vault, NEW_ID, "2026-03-01T00:00:00+00:00")
    _write_cache(vault, {NEW_ID: {"totals": BUCKET_NEW}})

    assert apply_ledger_totals_to_raw_sessions(vault, SINCE_2026) == (1, 1)
    assert load_session_tokens(vault)["sessions"][NEW_ID]["day"] == "2026-03-01"


# ── purge ────────────────────────────────────────────────────────────────


def _purge_fixture(tmp_path: Path) -> Path:
    """Vault with stale ledger stubs and raw totals, plus rows purge must keep."""
    vault = _vault(tmp_path)
    stale_raw_id = "33333333-3333-3333-3333-333333333333"
    _write_raw(vault, OLD_ID, "2025-06-01T00:00:00+00:00", totals=BUCKET_OLD)
    _write_raw(vault, stale_raw_id, "2025-07-01T00:00:00+00:00")
    _write_raw(vault, NEW_ID, "2026-03-01T00:00:00+00:00", totals=BUCKET_NEW)
    _write_cache(
        vault,
        {
            OLD_ID: {"totals": BUCKET_OLD},
            stale_raw_id: {"totals": BUCKET_OLD},
            NEW_ID: {"totals": BUCKET_NEW},
        },
    )

    def stub(agent: str, totals: dict, fp: str, day: str) -> dict:
        return {
            "agent": agent,
            "day": day,
            "totals": dict(totals),
            "fingerprint": fp,
            "last_activity": f"{day}T00:00:00+00:00",
            "in_raw": True,
            "metrics_only": False,
        }

    data = load_session_tokens(vault)
    data["sessions"] = {
        # Raw-seed overwrote the ledger fingerprint; totals still equal the bucket.
        OLD_ID: stub("cursor_ide", BUCKET_OLD, "2025-06-01T00:00:00+00:00", "2025-06-01"),
        # Ledger fingerprint from an older scan; totals no longer match the cache.
        stale_raw_id: stub(
            "cursor_ide", {"input": 5, "output": 1}, f"{FINGERPRINT_PREFIX}{stale_raw_id}:x", "2025-07-01"
        ),
        NEW_ID: stub("cursor_ide", BUCKET_NEW, f"{FINGERPRINT_PREFIX}{NEW_ID}:x", "2026-03-01"),
        "claude-session": stub("claude_code", BUCKET_OLD, "2025-06-01T00:00:00", "2025-06-01"),
    }
    save_session_tokens(vault, data)
    return vault


# @regression
def test_purge_drops_out_of_window_ledger_rows_and_strips_raw_totals(tmp_path: Path):
    """Purge removes ledger-derived stubs the lookback rejects and strips their raw token_totals."""
    vault = _purge_fixture(tmp_path)

    stripped, removed = purge_ledger_rows(vault, SINCE_2026)

    assert (stripped, removed) == (1, 2)
    sessions = load_session_tokens(vault)["sessions"]
    assert set(sessions) == {NEW_ID, "claude-session"}
    raw = vault / "raw" / "sessions"
    assert "token_totals:" not in (raw / f"{OLD_ID}.md").read_text(encoding="utf-8")
    assert "token_totals:" in (raw / f"{NEW_ID}.md").read_text(encoding="utf-8")


# @regression
def test_purge_removes_all_ledger_rows_when_cursor_ide_disabled(tmp_path: Path):
    """Disabling cursor_ide purges even in-window ledger rows; other agents stay."""
    vault = _purge_fixture(tmp_path)

    stripped, removed = purge_ledger_rows(vault, DISABLED)

    assert (stripped, removed) == (2, 3)
    assert set(load_session_tokens(vault)["sessions"]) == {"claude-session"}


# @regression
def test_purge_dry_run_reports_counts_and_writes_nothing(tmp_path: Path):
    """Purge dry-run returns the would-remove counts but leaves every file byte-identical."""
    vault = _purge_fixture(tmp_path)
    files = [*(vault / "raw" / "sessions").glob("*.md"), *(vault / "usage").glob("*.json")]
    before = {p: p.read_bytes() for p in files}

    assert purge_ledger_rows(vault, SINCE_2026, dry_run=True) == (1, 2)

    assert {p: p.read_bytes() for p in files} == before


# @regression
def test_purge_drops_undated_ledger_rows_without_lookback(tmp_path: Path):
    """Purge removes ledger stubs whose cache row is undated, even with no lookback set."""
    vault = _vault(tmp_path)
    _write_cache(
        vault,
        {
            OLD_ID: {"totals": BUCKET_OLD},
            NEW_ID: {"totals": BUCKET_NEW, "last_updated_ms": _ms("2026-03-01T00:00:00")},
        },
    )
    data = load_session_tokens(vault)
    data["sessions"] = {
        sid: {
            "agent": "cursor_ide",
            "day": "2026-03-01",
            "totals": dict(bucket),
            "fingerprint": f"{FINGERPRINT_PREFIX}{sid}:x",
            "last_activity": "2026-03-01T00:00:00+00:00",
            "in_raw": False,
            "metrics_only": True,
        }
        for sid, bucket in ((OLD_ID, BUCKET_OLD), (NEW_ID, BUCKET_NEW))
    }
    save_session_tokens(vault, data)

    assert purge_ledger_rows(vault, {}) == (0, 1)
    assert set(load_session_tokens(vault)["sessions"]) == {NEW_ID}


def test_purge_keeps_everything_when_no_ledger_rows_are_rejected(tmp_path: Path):
    """With no lookback, dated ledger rows stay and nothing is stripped or removed."""
    vault = _purge_fixture(tmp_path)

    assert purge_ledger_rows(vault, {}) == (0, 0)
    assert len(load_session_tokens(vault)["sessions"]) == 4


# @regression
@pytest.mark.parametrize("cache_rows", [None, {NEW_ID: {"totals": BUCKET_NEW}}], ids=["empty", "partial"])
def test_purge_keeps_in_window_ledger_rows_missing_from_cache(tmp_path: Path, cache_rows):
    """An empty or partial scan is not a rejection: in-window ledger stubs absent from the cache survive."""
    vault = _vault(tmp_path)
    _write_raw(vault, NEW_ID, "2026-03-01T00:00:00+00:00")
    if cache_rows is not None:
        _write_cache(vault, cache_rows)
    data = load_session_tokens(vault)
    data["sessions"] = {
        sid: {
            "agent": "cursor_ide",
            "day": "2026-03-01",
            "totals": dict(bucket),
            "fingerprint": f"{FINGERPRINT_PREFIX}{sid}:x",
            "last_activity": "2026-03-01T00:00:00+00:00",
            "in_raw": sid == NEW_ID,
            "metrics_only": sid != NEW_ID,
        }
        for sid, bucket in ((OLD_ID, BUCKET_OLD), (NEW_ID, BUCKET_NEW))
    }
    save_session_tokens(vault, data)

    assert purge_ledger_rows(vault, SINCE_2026) == (0, 0)
    assert set(load_session_tokens(vault)["sessions"]) == {OLD_ID, NEW_ID}


# @regression
def test_sync_reports_invalid_cursor_ide_lookback(tmp_path: Path):
    """A malformed cursor_ide lookback surfaces as a ledger skip line instead of a silent no-op."""
    vault = _vault(tmp_path)

    lines = sync_cursor_usage_ledger(vault, {"adapters": {"cursor_ide": {"since": "not-a-date"}}})

    assert len(lines) == 1
    assert lines[0].startswith("cursor usage ledger: skipped (invalid cursor_ide lookback: ")
    assert "not-a-date" in lines[0]


# ── migrate session-tokens ───────────────────────────────────────────────


def _migrate_dry(vault: Path, config: dict) -> dict:
    return run_migration(vault=vault, dry_run=True, config=config, adapters=[], skip_raw=True)


def _ledger_db(tmp_path: Path, tokens: dict[str, tuple[int, int]]) -> Path:
    """Global state.vscdb with one assistant bubble per composer: ``{id: (input, output)}``."""
    return make_cursor_ide_db(
        tmp_path / "state.vscdb",
        composers=[
            {
                "composer_id": cid,
                "bubbles": [
                    {
                        "bubble_id": f"b-{cid}",
                        "type": 2,
                        "text": "x",
                        "token_count": {"inputTokens": inp, "outputTokens": out},
                    }
                ],
            }
            for cid, (inp, out) in tokens.items()
        ],
    )


# @regression
def test_migrate_dry_run_counts_come_from_the_rescan_not_the_saved_cache(tmp_path: Path, monkeypatch):
    """With no saved ledger cache, dry-run would-upsert counts reflect the in-memory rescan."""
    db = _ledger_db(tmp_path, {NEW_ID: (70, 7)})
    monkeypatch.setattr(cursor_usage_ledger, "global_vscdb_path", lambda: db)
    vault = _vault(tmp_path)
    _write_raw(vault, NEW_ID, "2026-03-01T00:00:00+00:00")

    report = _migrate_dry(vault, SINCE_2026)

    assert (report["ledger_upserts"], report["ledger_raw_patched"]) == (1, 1)
    assert not cache_path(vault).exists()


# @regression
def test_migrate_dry_run_reports_ledger_work_without_writing(tmp_path: Path, monkeypatch, capsys):
    """migrate --dry-run reports ledger status, would-upsert/patch and would-remove counts, writing nothing."""
    db = _ledger_db(tmp_path, {OLD_ID: (40, 4), NEW_ID: (70, 7)})
    monkeypatch.setattr(cursor_usage_ledger, "global_vscdb_path", lambda: db)
    vault = _two_session_vault(tmp_path)
    data = load_session_tokens(vault)
    data["sessions"] = {
        OLD_ID: {
            "agent": "cursor_ide",
            "day": "2025-06-01",
            "totals": dict(BUCKET_OLD),
            "fingerprint": f"{FINGERPRINT_PREFIX}{OLD_ID}:x",
            "last_activity": "2025-06-01T00:00:00+00:00",
            "in_raw": True,
            "metrics_only": False,
        }
    }
    save_session_tokens(vault, data)
    files = [*(vault / "raw" / "sessions").glob("*.md"), *(vault / "usage").glob("*.json")]
    before = {p: p.read_bytes() for p in files}

    report = _migrate_dry(vault, SINCE_2026)

    assert report["ledger_upserts"] == 1
    assert report["ledger_raw_patched"] == 1
    assert report["ledger_removed"] == 1
    assert report["ledger_raw_stripped"] == 0
    assert any("would rescan" in line for line in report["ledger_status"])
    assert {p: p.read_bytes() for p in files} == before
    print_report(report)
    out = capsys.readouterr().out
    assert "cursor usage ledger upserts: 1" in out
    assert "cursor usage ledger rows removed: 1" in out


# @regression
def test_migrate_dry_run_reports_zero_ledger_work_when_cursor_ide_disabled(tmp_path: Path):
    """migrate --dry-run with cursor_ide disabled reports the skip and no ledger upserts."""
    vault = _two_session_vault(tmp_path)

    report = _migrate_dry(vault, DISABLED)

    assert report["ledger_upserts"] == 0
    assert report["ledger_raw_patched"] == 0
    assert report["ledger_status"] == ["cursor usage ledger: skipped (cursor_ide adapter disabled)"]


# ── coverage since ───────────────────────────────────────────────────────


def test_coverage_since_includes_cursor_ide(tmp_path: Path, monkeypatch):
    """Token coverage reports the earliest measured day for cursor_ide like cursor_cli."""
    monkeypatch.setattr("llmwiki.migrate_session_tokens.REGISTRY", {})
    days = {
        "2026-03-01": {"cursor_ide": {"input": 1}},
        "2026-02-01": {"cursor_ide": {"input": 1}, "cursor_cli": {"input": 1}},
        "2026-01-15": {"claude_code": {"input": 1}},
    }

    _known, since = _coverage_from_origins_and_raw(tmp_path / "none", {}, {"days": days})

    assert since == {"cursor_cli": "2026-02-01", "cursor_ide": "2026-02-01"}
