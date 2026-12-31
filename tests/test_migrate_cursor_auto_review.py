"""Issue #486: ``llmwiki migrate cursor-auto-review`` recovers wrongly skipped chats.

The old sync treated every ``approvalMode: auto-review`` Cursor chat as headless
and stamped it in ``sync.files``, so a later plain sync never looked at it again.
"""

# @layer: integration
# @regression

from __future__ import annotations

from pathlib import Path

from llmwiki import convert, migrate_cursor_auto_review
from llmwiki._frontmatter import parse_frontmatter
from llmwiki.adapters.contrib.cursor_cli import CursorCliAdapter
from llmwiki.cli import build_parser
from llmwiki.state_store import mtime_to_iso, read_state, update_state
from tests.test_cursor_cli_exclude_headless import _make_cursor_store

INTERACTIVE_ID = "aaaaaaaa-1111-2222-3333-444444444444"
SYNTH_ID = "bbbbbbbb-1111-2222-3333-444444444444"
SYNTH_PLAIN_ID = "cccccccc-1111-2222-3333-444444444444"
SUBAGENT_ID = "dddddddd-1111-2222-3333-444444444444"
CORRUPT_ID = "eeeeeeee-1111-2222-3333-444444444444"
OTHER_KEY = "claude_code::.claude/projects/demo/session.jsonl"

INTERACTIVE = {
    "mode": "default",
    "isRunEverything": False,
    "approvalMode": "auto-review",
    "lastUsedModel": "composer-2.5",
}


def _store(home: Path, chat_id: str, meta: dict, messages: list[dict] | None = None) -> Path:
    folder = home / ".cursor" / "chats" / "aabbccddeeff" / chat_id
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "store.db"
    db.unlink(missing_ok=True)
    _make_cursor_store(
        db,
        messages,
        store_meta={"agentId": chat_id, "createdAt": 1_776_333_600_000, **meta},
    )
    return db


def _key(chat_id: str) -> str:
    """The ``sync.files`` key the sync itself uses for one chat store."""
    (ref,) = [r for r in CursorCliAdapter().discover_session_refs() if chat_id in r.key]
    return f"cursor_cli::{ref.key}"


def _stamp_as_skipped(vault: Path, *chat_ids: str) -> None:
    """Record each store's current mtime, as a sync that skipped it did."""
    refs = CursorCliAdapter().discover_session_refs()
    stamps = {
        f"cursor_cli::{ref.key}": mtime_to_iso(ref.mtime)
        for ref in refs
        if any(chat_id in ref.key for chat_id in chat_ids)
    }
    assert len(stamps) == len(chat_ids)

    def mutate(state: dict) -> dict:
        state["sync"]["files"].update(stamps)
        return state

    update_state(mutate, vault / "llmwiki-state.json")


def _files(vault: Path) -> dict[str, str]:
    return read_state(vault / "llmwiki-state.json")["sync"]["files"]


def _sync(vault: Path) -> list[Path]:
    convert.discover_adapters()
    assert convert.convert_all(
        adapters=["cursor_cli"],
        out_dir=vault / "raw" / "sessions",
        state_file=vault / "llmwiki-state.json",
        config_file=vault / "no-sessions-config.json",
        include_current=True,
    ) == 0
    return sorted((vault / "raw" / "sessions").rglob("*.md"))


def _migrate(vault: Path, *options: str) -> int:
    args = build_parser().parse_args(
        ["migrate", "cursor-auto-review", "--vault", str(vault), *options]
    )
    return args.func(args)


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    (vault / "raw" / "sessions").mkdir(parents=True)
    (vault / "wiki").mkdir()
    return vault


def _seed_wrongly_skipped(home: Path, vault: Path) -> None:
    _store(home, INTERACTIVE_ID, INTERACTIVE)
    _store(home, SYNTH_ID, {"mode": "search", "approvalMode": "auto-review"})
    _store(home, SYNTH_PLAIN_ID, {"mode": "search"})
    _store(home, SUBAGENT_ID, {**INTERACTIVE, "subagentInfo": {"typeName": "code-reviewer"}})
    _stamp_as_skipped(vault, INTERACTIVE_ID, SYNTH_ID, SYNTH_PLAIN_ID, SUBAGENT_ID)

    def mutate(state: dict) -> dict:
        state["sync"]["files"][OTHER_KEY] = mtime_to_iso(1_700_000_000.0)
        state["synth"]["files"]["kept.md"] = mtime_to_iso(1_700_000_000.0)
        return state

    update_state(mutate, vault / "llmwiki-state.json")


def test_migrate_then_sync_imports_the_skipped_chat_exactly_once(
    tmp_path: Path, settings_sandbox, capsys,
) -> None:
    """The stamped interactive chat is stuck until migrate, then imported once; reruns are no-ops."""
    vault = _vault(tmp_path)
    _seed_wrongly_skipped(settings_sandbox.home, vault)
    assert _sync(vault) == []
    before = read_state(vault / "llmwiki-state.json")
    interactive = _key(INTERACTIVE_ID)

    assert _migrate(vault) == 0

    expected = dict(before["sync"]["files"])
    del expected[interactive]
    assert _files(vault) == expected
    assert read_state(vault / "llmwiki-state.json")["synth"] == before["synth"]

    (raw,) = _sync(vault)
    meta, _ = parse_frontmatter(raw.read_text(encoding="utf-8"))
    assert meta["sessionId"] == INTERACTIVE_ID
    assert str(meta["is_headless"]).lower() == "false"

    again = migrate_cursor_auto_review.run_migration(vault=vault)
    assert again["released"] == []
    assert again["already_imported"] == 1
    assert again["errors"] == []
    capsys.readouterr()
    assert _migrate(vault) == 0
    assert _sync(vault) == [raw]


def test_dry_run_reports_the_release_and_changes_nothing(
    tmp_path: Path, settings_sandbox, capsys,
) -> None:
    """``--dry-run`` names what would be released and leaves state and raw/ untouched."""
    vault = _vault(tmp_path)
    _seed_wrongly_skipped(settings_sandbox.home, vault)
    state_file = vault / "llmwiki-state.json"
    before = state_file.read_bytes()

    result = migrate_cursor_auto_review.run_migration(vault=vault, dry_run=True)
    assert result["dry_run"] is True
    assert result["released"] == [_key(INTERACTIVE_ID)]
    capsys.readouterr()
    assert _migrate(vault, "--dry-run") == 0
    assert capsys.readouterr().out.strip()

    assert state_file.read_bytes() == before
    assert list((vault / "raw" / "sessions").iterdir()) == []


def test_older_raw_copy_of_the_chat_is_updated_in_place(
    tmp_path: Path, settings_sandbox,
) -> None:
    """A chat imported before it switched to auto-review is refreshed, not duplicated."""
    home = settings_sandbox.home
    vault = _vault(tmp_path)
    first = [{"role": "user", "content": "<user_query>sketch the birdhouse</user_query>"}]
    _store(home, INTERACTIVE_ID, {"mode": "default", "approvalMode": "unrestricted"}, first)
    (raw,) = _sync(vault)
    assert "paint it green" not in raw.read_text(encoding="utf-8")

    resumed = [*first, {"role": "user", "content": "<user_query>paint it green</user_query>"}]
    _store(home, INTERACTIVE_ID, INTERACTIVE, resumed)
    _stamp_as_skipped(vault, INTERACTIVE_ID)
    assert _sync(vault) == [raw]
    assert "paint it green" not in raw.read_text(encoding="utf-8")

    assert _migrate(vault) == 0
    assert _sync(vault) == [raw]
    text = raw.read_text(encoding="utf-8")
    assert "paint it green" in text
    assert "approvalMode: auto-review" in text


def test_corrupt_store_is_reported_and_keeps_its_stamp(
    tmp_path: Path, settings_sandbox, capsys,
) -> None:
    """An unreadable store is listed as an error without blocking the other releases."""
    home = settings_sandbox.home
    vault = _vault(tmp_path)
    _store(home, INTERACTIVE_ID, INTERACTIVE)
    _store(home, CORRUPT_ID, INTERACTIVE).write_bytes(b"this is not a sqlite database")
    _stamp_as_skipped(vault, INTERACTIVE_ID, CORRUPT_ID)
    corrupt, interactive = _key(CORRUPT_ID), _key(INTERACTIVE_ID)
    stamp = _files(vault)[corrupt]

    preview = migrate_cursor_auto_review.run_migration(vault=vault, dry_run=True)
    assert preview["released"] == [interactive]
    assert CORRUPT_ID in str(preview["errors"])

    capsys.readouterr()
    assert _migrate(vault) == 1
    output = capsys.readouterr()
    assert CORRUPT_ID in output.out + output.err
    assert _files(vault) == {corrupt: stamp}
