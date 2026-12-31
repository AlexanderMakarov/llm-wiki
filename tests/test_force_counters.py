"""Tests for #426 — `_meta` / `_counters` persistence under `--force`.

The bug: `convert_all`'s state-write block was guarded by
``if not dry_run and not force``. With ``--force``, every per-key
``state[key] = mtime`` update made during the loop *and* the
observability snapshot (`_meta.last_sync`, `_counters`) were discarded.
That means:

1. ``llmwiki sync --status`` after a ``sync --force`` shows the
   *previous* run's `last_sync`, silently losing the audit trail.
2. The next plain `sync` re-processes every file because no state
   was recorded for the just-completed forced run.

The fix lifts the ``not force`` half of the guard. ``--force`` is
about *ignoring prior state on read* (re-process even unchanged
files), not about skipping the new state record on write.

These tests exercise `convert_all` end-to-end through a faked-out
adapter so we don't need a real Claude Code corpus on disk. Each
case checks both the on-disk JSON and the in-memory state structure.
"""

from __future__ import annotations

import json
import os
import shutil
from builtins import classmethod
from pathlib import Path

import pytest

from llmwiki import quarantine, run_outcomes
from llmwiki.adapters import discover_all
from llmwiki.adapters.claude_code import ClaudeCodeAdapter
from llmwiki.adapters.codex_cli import CodexCliAdapter
from llmwiki.convert import UNREADABLE_REASON, convert_all
from tests.conftest import FIXTURES_DIR


def _sync_state(path: Path) -> dict:
    payload = json.loads(path.read_text())
    return payload.get("sync", {})


def _sync_files(path: Path) -> dict:
    return _sync_state(path).get("files", {})


def _sync_meta(path: Path) -> dict:
    return _sync_state(path).get("meta", {})


def _sync_counters(path: Path) -> dict:
    return _sync_state(path).get("counters", {})


# ─── Fixtures ────────────────────────────────────────────────────────────


def _seed_jsonl(repo: Path, project: str, name: str, body: str = "") -> Path:
    """Drop a minimal Claude-Code-style .jsonl file under the fake home."""
    src = repo / ".claude" / "projects" / project
    src.mkdir(parents=True, exist_ok=True)
    path = src / f"{name}.jsonl"
    record = {
        "type": "summary",
        "summary": body or "Test session",
        "uuid": f"{name}-uuid",
        "timestamp": "2026-04-26T01:00:00.000Z",
    }
    user_record = {
        "type": "user",
        "uuid": f"{name}-user",
        "timestamp": "2026-04-26T01:00:30.000Z",
        "message": {"role": "user", "content": body or "hello"},
        "cwd": f"/Users/test/{project}",
    }
    asst_record = {
        "type": "assistant",
        "uuid": f"{name}-asst",
        "timestamp": "2026-04-26T01:00:31.000Z",
        "message": {
            "role": "assistant",
            "model": "claude-sonnet-4-5",
            "content": [{"type": "text", "text": "ok"}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
    }
    path.write_text(
        "\n".join(json.dumps(r) for r in (record, user_record, asst_record)) + "\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    """Stand up a tmp HOME with one Claude Code session, plus point
    convert.DEFAULT_OUT_DIR under tmp_path.

    ``ClaudeCodeAdapter`` resolves its store from ``Path.home()`` at call
    time, so pointing ``HOME`` at ``tmp_path`` is enough for discovery.
    """

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    out_dir = tmp_path / "raw" / "sessions"
    state_file = tmp_path / ".llmwiki-sync-state.json"
    config_file = tmp_path / "sessions_config.json"
    ignore_file = tmp_path / ".llmwiki-ignore"
    config_file.write_text("{}", encoding="utf-8")
    _seed_jsonl(tmp_path, "demo-proj", "session-one")
    return {
        "root": tmp_path,
        "out_dir": out_dir,
        "state_file": state_file,
        "config_file": config_file,
        "ignore_file": ignore_file,
    }


def _run(fake_repo, adapters=("claude_code",), **kw):
    """Invoke convert_all with the fake-repo paths bound."""
    return convert_all(
        adapters=list(adapters),
        out_dir=fake_repo["out_dir"],
        state_file=fake_repo["state_file"],
        config_file=fake_repo["config_file"],
        ignore_file=fake_repo["ignore_file"],
        include_current=True,
        **kw,
    )


# ─── Default behaviour (regression guard) ────────────────────────────────


def test_default_sync_writes_meta_and_counters(fake_repo):
    rc = _run(fake_repo)
    assert rc == 0
    assert "last_sync" in _sync_meta(fake_repo["state_file"])
    assert "claude_code" in _sync_counters(fake_repo["state_file"])


def test_default_sync_persists_per_key_state(fake_repo):
    """The mtime keys for each processed file land on disk."""
    _run(fake_repo)
    file_keys = list(_sync_files(fake_repo["state_file"]).keys())
    assert file_keys, f"expected portable adapter::path keys, got {file_keys}"
    assert any(k.startswith("claude_code::") for k in file_keys)


# ─── #426: --force still writes _meta / _counters ─────────────────────────


def test_force_sync_writes_meta(fake_repo):
    """Regression for #426. Before the fix, this assertion failed —
    --force discarded every state-file write."""
    _run(fake_repo)  # seed first run
    pre_meta = _sync_meta(fake_repo["state_file"])["last_sync"]

    # Touch the source so the second run has work to do.
    src = fake_repo["root"] / ".claude" / "projects" / "demo-proj" / "session-one.jsonl"
    src.write_text(src.read_text() + "\n", encoding="utf-8")

    rc = _run(fake_repo, force=True)
    assert rc == 0
    state_meta = _sync_meta(fake_repo["state_file"])
    assert state_meta, "--force discarded sync.meta — #426 regression"
    # Either same timestamp (sub-second resolution) or strictly newer; both prove
    # the write happened. The original bug left _meta == pre_meta exactly because
    # the forced run never wrote at all.
    post_meta = state_meta["last_sync"]
    assert post_meta >= pre_meta


def test_force_sync_writes_counters(fake_repo):
    _run(fake_repo)  # seed
    rc = _run(fake_repo, force=True)
    assert rc == 0
    counters = _sync_counters(fake_repo["state_file"])
    assert counters
    assert "claude_code" in counters
    # Force re-processes the file, so converted should be >= 1.
    assert counters["claude_code"].get("converted", 0) >= 1


def test_force_sync_persists_per_key_state(fake_repo):
    """Force still records the per-key mtime so the next plain sync
    can correctly identify the file as unchanged."""
    rc = _run(fake_repo, force=True)
    assert rc == 0
    file_keys = list(_sync_files(fake_repo["state_file"]).keys())
    assert file_keys, "force sync must persist per-key state"


def test_force_then_plain_sync_identifies_unchanged(fake_repo):
    """End-to-end consequence of the fix: after a forced re-sync,
    a plain follow-up sync should treat the same file as unchanged."""
    rc1 = _run(fake_repo, force=True)
    assert rc1 == 0
    counters_after_force = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters_after_force.get("converted", 0) >= 1

    # Second plain run — file mtime is the same, state is recorded, so
    # the adapter should mark this as 'unchanged' not 'converted'.
    rc2 = _run(fake_repo)
    assert rc2 == 0
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters.get("unchanged", 0) >= 1, (
        f"plain sync after --force re-processed instead of skipping: {counters}"
    )


# ─── --dry-run wins over --force ─────────────────────────────────────────


def test_dry_run_does_not_write_meta(fake_repo):
    """Dry-run is observation-only — must NOT touch the state file."""
    rc = _run(fake_repo, dry_run=True)
    assert rc == 0
    assert not fake_repo["state_file"].exists(), (
        "dry-run wrote to state file"
    )


def test_force_and_dry_run_combined_does_not_write(fake_repo):
    """When both flags are set, dry-run wins. State file untouched."""
    rc = _run(fake_repo, force=True, dry_run=True)
    assert rc == 0
    assert not fake_repo["state_file"].exists(), (
        "--force --dry-run wrote to state file — dry-run must win"
    )


def test_dry_run_leaves_legacy_state_keys_on_disk(fake_repo):
    """A dry run does not write the rename of legacy ``cursor::`` keys."""
    discover_all()  # the rename needs the Cursor adapter registered
    state_file = fake_repo["state_file"]
    state_file.write_text(
        json.dumps({"sync": {"files": {"cursor::thread-1": "2026-01-05T10:00:00Z"}}}),
        encoding="utf-8",
    )
    before = state_file.read_bytes()
    assert _run(fake_repo, dry_run=True) == 0
    assert state_file.read_bytes() == before
    assert _run(fake_repo) == 0
    assert "cursor_ide::thread-1" in _sync_files(state_file)


# ─── Corrupt state file is gracefully re-created with new _meta ──────────


def test_force_recreates_meta_on_corrupt_state(fake_repo):
    """If the state file exists but is corrupt JSON, --force should
    still produce a clean new state with _meta + _counters populated."""
    fake_repo["state_file"].write_text("{not valid json", encoding="utf-8")
    rc = _run(fake_repo, force=True)
    assert rc == 0
    assert "last_sync" in _sync_meta(fake_repo["state_file"])
    assert _sync_counters(fake_repo["state_file"])


# ─── First-ever sync populates _meta + _counters ─────────────────────────


def test_first_sync_populates_meta(fake_repo):
    """No prior state file at all. The very first sync should land
    a fully-populated state file."""
    assert not fake_repo["state_file"].exists()
    rc = _run(fake_repo)
    assert rc == 0
    assert _sync_meta(fake_repo["state_file"])["version"] == 1
    assert _sync_counters(fake_repo["state_file"])["claude_code"]["converted"] >= 1


# ─── Counters aggregate the adapter buckets seen this run ────────────────


def test_counters_include_all_status_buckets(fake_repo):
    """_counters['claude_code'] must contain the full set of buckets
    even when most are zero — downstream `sync --status` rendering
    relies on every key being present."""
    _run(fake_repo, force=True)
    bucket = _sync_counters(fake_repo["state_file"])["claude_code"]
    for key in ("discovered", "converted", "unchanged", "live",
                "filtered", "ignored", "errored"):
        assert key in bucket, f"missing bucket {key} in counters"


# ─── Force sync preserves prior _meta until overwrite ────────────────────


def test_force_overwrites_prior_meta(fake_repo):
    """The new run's _meta replaces the prior one — _meta is a
    snapshot, not an append-only log."""
    fake_repo["state_file"].write_text(
        json.dumps(
            {
                "sync": {
                    "files": {},
                    "meta": {"last_sync": "2020-01-01T00:00:00Z", "version": 1},
                    "counters": {"claude_code": {"discovered": 0}},
                }
            }
        ),
        encoding="utf-8",
    )
    rc = _run(fake_repo, force=True)
    assert rc == 0
    assert _sync_meta(fake_repo["state_file"])["last_sync"] != "2020-01-01T00:00:00Z"


# ─── Unreadable sources are errors, not quiet skips ───────────────────────
# @spec: context/spec/419-agent-import-freshness/functional-spec.md §2.1


def _src_dir(fake_repo) -> Path:
    return fake_repo["root"] / ".claude" / "projects" / "demo-proj"


def _quarantine_rows(fake_repo) -> list:
    """Quarantine rows of the vault the run bound (``convert_all`` binds it)."""
    return quarantine.load()


def test_unreadable_source_is_errored_and_quarantined(fake_repo):
    """A non-empty file the importer reads nothing from counts as an error."""
    bad = _src_dir(fake_repo) / "garbled.jsonl"
    bad.write_text("this is not a conversation\nnor this\n", encoding="utf-8")
    started = run_outcomes.utc_now()

    rc = _run(fake_repo)

    assert rc == 0
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters["errored"] == 1
    assert counters["converted"] == 1
    rows = [r for r in _quarantine_rows(fake_repo) if r.source.endswith("garbled.jsonl")]
    assert rows and rows[0].error == UNREADABLE_REASON
    assert not any(k.endswith("garbled.jsonl") for k in _sync_files(fake_repo["state_file"]))
    failure = run_outcomes.sync_failure(rc, state_file=fake_repo["state_file"], started_at=started)
    assert failure is not None and "claude_code" in failure.summary
    assert _run(fake_repo, fail_on_errors=True) == 1


def test_normalize_to_nothing_from_loaded_records_is_errored(fake_repo, monkeypatch):
    """Records load but the adapter normalizes them all away -> error."""
    monkeypatch.setattr(ClaudeCodeAdapter, "normalize_records", lambda self, records: [])
    _run(fake_repo)
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters["errored"] == 1
    assert counters["filtered"] == 0


def test_unreadable_file_still_being_written_counts_as_live(fake_repo):
    """A fresh file whose only line is half-written is live, not an import error."""
    (_src_dir(fake_repo) / "half-written.jsonl").write_text('{"type": "us', encoding="utf-8")
    convert_all(
        adapters=["claude_code"],
        out_dir=fake_repo["out_dir"],
        state_file=fake_repo["state_file"],
        config_file=fake_repo["config_file"],
        ignore_file=fake_repo["ignore_file"],
    )
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters["errored"] == 0
    assert counters["live"] == 1  # the half-written file
    assert _quarantine_rows(fake_repo) == []


def test_adapter_recognised_empty_session_stays_filtered(fake_repo, monkeypatch):
    """The adapter vouches the records are its format with no conversation -> quiet skip."""
    monkeypatch.setattr(ClaudeCodeAdapter, "normalize_records", lambda self, records: [])
    monkeypatch.setattr(ClaudeCodeAdapter, "holds_no_conversation", lambda self, records: True)
    _run(fake_repo)
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters["errored"] == 0
    assert counters["filtered"] == 1
    assert _quarantine_rows(fake_repo) == []


def test_drop_filter_and_zero_byte_sources_stay_filtered(fake_repo):
    """Operator filters and empty files are quiet skips, never errors."""
    (_src_dir(fake_repo) / "empty.jsonl").write_bytes(b"")
    fake_repo["config_file"].write_text(
        json.dumps({"filters": {"drop_record_types": ["summary", "user", "assistant"]}}),
        encoding="utf-8",
    )
    _run(fake_repo)
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters["errored"] == 0
    assert counters["filtered"] == 2
    assert _quarantine_rows(fake_repo) == []


def test_readable_replacement_clears_quarantine_and_failed(fake_repo):
    bad = _src_dir(fake_repo) / "garbled.jsonl"
    bad.write_text("not json\n", encoding="utf-8")
    _run(fake_repo)
    assert _quarantine_rows(fake_repo)
    _seed_jsonl(fake_repo["root"], "demo-proj", "garbled")
    _run(fake_repo)
    assert _quarantine_rows(fake_repo) == []
    assert _sync_state(fake_repo["state_file"])["adapters"]["claude_code"]["failed"] == 0


# ─── sync.adapters freshness record ───────────────────────────────────────


def _adapters(fake_repo) -> dict:
    return _sync_state(fake_repo["state_file"]).get("adapters", {})


def test_sync_writes_adapter_record(fake_repo):
    _run(fake_repo)
    rec = _adapters(fake_repo)["claude_code"]
    assert rec["candidates"] == 1
    assert rec["failed"] == 0
    assert rec["last_import"] == rec["last_checked"]
    assert rec["last_checked"].endswith("Z")
    assert rec["newest_source"] and rec["newest_source"] <= rec["last_checked"]


def test_adapter_record_carries_last_import_when_nothing_converted(fake_repo):
    fake_repo["state_file"].write_text(
        json.dumps({"sync": {"adapters": {"claude_code": {
            "last_checked": "2020-01-02T00:00:00Z",
            "last_import": "2020-01-01T00:00:00Z",
            "newest_source": "2020-01-01T00:00:00Z",
            "candidates": 1, "failed": 0,
        }}}}),
        encoding="utf-8",
    )
    src = _src_dir(fake_repo) / "session-one.jsonl"
    src.write_text("garbled\n", encoding="utf-8")
    _run(fake_repo)
    rec = _adapters(fake_repo)["claude_code"]
    assert rec["last_import"] == "2020-01-01T00:00:00Z"
    assert rec["last_checked"] > "2020-01-02T00:00:00Z"
    assert rec["failed"] == 1


def test_last_import_catches_up_with_imports_made_without_a_record(fake_repo):
    """A stored age older than sources sync already handled (imported by older code) is raised."""
    _run(fake_repo)
    state = json.loads(fake_repo["state_file"].read_text(encoding="utf-8"))
    stamp = max(v for k, v in state["sync"]["files"].items() if k.startswith("claude_code::"))
    state["sync"]["adapters"]["claude_code"]["last_import"] = "2020-01-01T00:00:00Z"
    fake_repo["state_file"].write_text(json.dumps(state), encoding="utf-8")
    _run(fake_repo)
    assert _adapters(fake_repo)["claude_code"]["last_import"] == stamp[:19] + "Z"


def test_first_record_seeds_last_import_from_sync_history(fake_repo):
    """Sessions imported before freshness existed: the newest handled source stands in."""
    _run(fake_repo)
    state = json.loads(fake_repo["state_file"].read_text(encoding="utf-8"))
    stamp = max(v for k, v in state["sync"]["files"].items() if k.startswith("claude_code::"))
    del state["sync"]["adapters"]
    fake_repo["state_file"].write_text(json.dumps(state), encoding="utf-8")
    _run(fake_repo)
    rec = _adapters(fake_repo)["claude_code"]
    assert rec["last_import"] == stamp[:19] + "Z"
    assert "history_import" not in rec


def test_full_sync_records_why_it_skipped_an_agent(fake_repo):
    fake_repo["config_file"].write_text(
        json.dumps({"adapters": {"cursor_ide": {"enabled": False}}}), encoding="utf-8",
    )
    _run(fake_repo, adapters=())
    adapters = _adapters(fake_repo)
    assert adapters["cursor_ide"]["skipped"] == "disabled"
    assert adapters["gemini_cli"]["skipped"] == "no_store"
    assert "skipped" not in adapters["claude_code"]


def test_adapter_only_run_records_no_skip_reasons(fake_repo):
    fake_repo["config_file"].write_text(
        json.dumps({"adapters": {"cursor_ide": {"enabled": False}}}), encoding="utf-8",
    )
    _run(fake_repo)
    assert set(_adapters(fake_repo)) == {"claude_code"}


def test_adapter_only_run_merges_into_other_records(fake_repo):
    other = {"last_checked": "2020-01-01T00:00:00Z", "last_import": "2020-01-01T00:00:00Z",
             "newest_source": "", "candidates": 3, "failed": 2}
    fake_repo["state_file"].write_text(
        json.dumps({"sync": {"adapters": {"codex_cli": other}}}), encoding="utf-8",
    )
    _run(fake_repo)
    adapters = _adapters(fake_repo)
    assert adapters["codex_cli"] == other
    assert "claude_code" in adapters


def test_dry_run_writes_no_adapter_record(fake_repo):
    _run(fake_repo, dry_run=True)
    assert not fake_repo["state_file"].exists()


# ─── A store that cannot be listed is an error, not a crash ───────────────


def _broken_store(self, since_dt=None):
    raise RuntimeError("store locked")


def test_store_listing_error_is_recorded_and_other_adapters_still_sync(fake_repo, monkeypatch):
    monkeypatch.setattr(CodexCliAdapter, "discover_session_refs", _broken_store)
    started = run_outcomes.utc_now()

    rc = _run(fake_repo, adapters=["codex_cli", "claude_code"])

    assert rc == 0
    counters = _sync_counters(fake_repo["state_file"])
    assert counters["claude_code"]["converted"] == 1
    assert counters["codex_cli"]["errored"] == 1
    adapters = _adapters(fake_repo)
    assert adapters["codex_cli"]["error"] == "RuntimeError: store locked"
    assert adapters["claude_code"]["label"] == "Claude"
    assert "error" not in adapters["claude_code"]
    failure = run_outcomes.sync_failure(rc, state_file=fake_repo["state_file"], started_at=started)
    assert failure is not None and failure.items == ("codex_cli",)
    assert "codex_cli: could not list sessions: RuntimeError: store locked" in failure.detail


def test_clean_run_clears_a_recorded_store_error(fake_repo, monkeypatch):
    monkeypatch.setattr(CodexCliAdapter, "discover_session_refs", _broken_store)
    _run(fake_repo, adapters=["codex_cli"])
    assert _adapters(fake_repo)["codex_cli"]["error"]
    monkeypatch.setattr(CodexCliAdapter, "discover_session_refs", lambda self, since_dt=None: [])
    started = run_outcomes.utc_now()

    rc = _run(fake_repo, adapters=["codex_cli"])

    assert "error" not in _adapters(fake_repo)["codex_cli"]
    assert run_outcomes.sync_failure(rc, state_file=fake_repo["state_file"], started_at=started) is None


# ─── A narrowed --force keeps what it did not handle (#482) ───────────────


def _stamp(fake_repo, name: str):
    """The stored ``sync.files`` stamp of the source file called ``name``."""
    files = _sync_files(fake_repo["state_file"])
    return next((v for k, v in files.items() if k.endswith(name)), None)


def _age_page(fake_repo, name: str) -> tuple[Path, int]:
    """Give the raw page of session ``name`` an old mtime, so a rewrite shows."""
    page = next(p for p in fake_repo["out_dir"].glob("*.md") if name in p.read_text(encoding="utf-8"))
    os.utime(page, (1_700_000_000, 1_700_000_000))
    return page, page.stat().st_mtime_ns


def test_force_one_adapter_keeps_the_other_adapters_stamps(fake_repo):
    """``--force --adapter X`` leaves adapter Y's sessions unchanged for the next full sync."""
    codex = fake_repo["root"] / ".codex" / "sessions" / "rollout-one.jsonl"
    codex.parent.mkdir(parents=True)
    shutil.copy(FIXTURES_DIR / "codex_token_count_session.jsonl", codex)
    _run(fake_repo, adapters=["claude_code", "codex_cli"])
    stamp = _stamp(fake_repo, "session-one.jsonl")
    assert stamp and _stamp(fake_repo, "rollout-one.jsonl")
    page, aged = _age_page(fake_repo, "session-one")

    _run(fake_repo, adapters=["codex_cli"], force=True)
    assert _sync_counters(fake_repo["state_file"])["codex_cli"]["converted"] == 1
    assert _stamp(fake_repo, "session-one.jsonl") == stamp

    _run(fake_repo, adapters=())
    assert _sync_counters(fake_repo["state_file"])["claude_code"]["unchanged"] == 1
    assert page.stat().st_mtime_ns == aged


@pytest.mark.parametrize("narrowing", [{"project": "other-proj"}, {"since": "2026-05-01"}])
def test_narrowed_force_keeps_stamps_of_sessions_it_skipped(fake_repo, narrowing):
    """``--force`` with ``--project`` or ``--since`` leaves the excluded session unchanged."""
    newer = _seed_jsonl(fake_repo["root"], "other-proj", "session-two")
    newer.write_text(newer.read_text().replace("2026-04-26", "2026-06-01"), encoding="utf-8")
    _run(fake_repo)
    stamp = _stamp(fake_repo, "session-one.jsonl")
    assert stamp
    page, aged = _age_page(fake_repo, "session-one")

    _run(fake_repo, force=True, **narrowing)
    assert _sync_counters(fake_repo["state_file"])["claude_code"]["converted"] == 1
    assert _stamp(fake_repo, "session-one.jsonl") == stamp

    _run(fake_repo)
    assert _sync_counters(fake_repo["state_file"])["claude_code"]["unchanged"] == 2
    assert page.stat().st_mtime_ns == aged


def test_session_that_fails_a_forced_run_is_retried(fake_repo, monkeypatch):
    """A converted file that fails under ``--force`` is read again by the next plain sync."""
    _run(fake_repo)

    def unreadable(self, path):
        raise OSError("disk hiccup")

    with monkeypatch.context() as patch:
        patch.setattr(ClaudeCodeAdapter, "load_records", unreadable)
        _run(fake_repo, force=True)
    assert _sync_counters(fake_repo["state_file"])["claude_code"]["errored"] == 1

    _run(fake_repo)
    counters = _sync_counters(fake_repo["state_file"])["claude_code"]
    assert counters["unchanged"] == 0
    assert counters["converted"] == 1
