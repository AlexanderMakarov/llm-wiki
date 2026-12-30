"""Gemini adapter: Antigravity CLI and Gemini CLI stores through load, normalize and sync.

# @spec: 475-gemini-cli-support
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from llmwiki.adapters import discover_all
from llmwiki.adapters.contrib.gemini_cli import GeminiCliAdapter
from llmwiki.convert import compute_token_totals, convert_all
from llmwiki.migrate_session_tokens import run_migration
from llmwiki.session_tokens_usage import load_session_tokens
from llmwiki.state_store import mtime_to_iso
from tests.conftest import REPO_ROOT

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "gemini_cli"
SNAPSHOTS = REPO_ROOT / "tests" / "snapshots" / "gemini_cli"

MAIN = "11111111-0000-4000-8000-000000000001"
SCRIPTED = "22222222-0000-4000-8000-000000000002"
CHILD = "33333333-0000-4000-8000-000000000003"
SCRIPTED_CHILD = "44444444-0000-4000-8000-000000000004"
FOLDER = "file:///home/USER/work/demo-app"
LONG_AGO = 1_767_800_000


def _place(source: Path | str, target: Path) -> Path:
    """Copy a fixture (or write text) to ``target`` with an old mtime."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(source, Path):
        shutil.copy(source, target)
    else:
        target.write_text(source, encoding="utf-8")
    os.utime(target, (LONG_AGO, LONG_AGO))
    return target


def _agy(root: Path, conversation: str, source: Path | str = FIXTURES / "agy_transcript.jsonl") -> Path:
    logs = root / "antigravity-cli" / "brain" / conversation / ".system_generated" / "logs"
    return _place(source, logs / "transcript_full.jsonl")


def _summaries(root: Path, rows: list[tuple[str, str, str, str, int]]) -> None:
    """Rows are (id, title, workspace_uris, parent id, non_top_level)."""
    db = root / "antigravity-cli" / "conversation_summaries.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id text, title text, "
        "workspace_uris text, parent_conversation_id text, non_top_level integer)"
    )
    con.executemany("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)", rows)
    con.commit()
    con.close()


def _chat(root: Path, name: str, source: Path | str, project: str = "demo-app") -> Path:
    return _place(source, root / "tmp" / project / "chats" / name)


def _adapter(root: Path) -> GeminiCliAdapter:
    return GeminiCliAdapter({"adapters": {"gemini_cli": {"roots": [str(root)]}}})


def _records(root: Path, path: Path) -> list[dict[str, Any]]:
    adapter = _adapter(root)
    return adapter.normalize_records(adapter.load_records(path))


def _prompts(records: list[dict[str, Any]]) -> list[str]:
    return [
        r["message"]["content"]
        for r in records
        if r["type"] == "user" and isinstance(r["message"]["content"], str)
    ]


def _blocks(records: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [
        b
        for r in records
        if "message" in r and isinstance(r["message"]["content"], list)
        for b in r["message"]["content"]
        if b["type"] == kind
    ]


def _jsonl(*records: dict[str, Any]) -> str:
    return "".join(json.dumps(r) + "\n" for r in records)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """One store with every kind of conversation and the files kept beside them."""
    root = tmp_path / ".gemini"
    for conversation in (MAIN, SCRIPTED):
        _agy(root, conversation)
    for conversation in (CHILD, SCRIPTED_CHILD):
        _agy(root, conversation, FIXTURES / "agy_subagent.jsonl")
    _summaries(
        root,
        [
            (MAIN, "Check the notes", json.dumps([FOLDER]), "", 0),
            (SCRIPTED, "", json.dumps([FOLDER]), "", 1),
            (CHILD, "", json.dumps([FOLDER]), MAIN, 1),
            (SCRIPTED_CHILD, "", json.dumps([FOLDER]), SCRIPTED, 1),
        ],
    )
    _chat(root, "session-2026-01-06T09-00-aaaaaaaa.jsonl", FIXTURES / "gemini_session.jsonl")
    _chat(root, "session-2026-01-04T08-00-bbbbbbbb.json", FIXTURES / "gemini_session_legacy.json")
    _place("/home/USER/work/Demo App\n", root / "tmp" / "demo-app" / ".project_root")
    return root


# ── discovery ──────────────────────────────────────────────────────────


def test_only_conversation_files_are_discovered(root: Path):
    """Partial copies, prompt history and logs beside conversations are never picked up."""
    logs = root / "antigravity-cli" / "brain" / MAIN / ".system_generated" / "logs"
    for stray in (
        logs / "transcript.jsonl",
        logs / "chunks" / "transcript_full" / "00000000.jsonl",
        root / "antigravity-cli" / "history.jsonl",
        root / "tmp" / "demo-app" / "logs.json",
        root / "tmp" / "demo-app" / "logs" / "session-x.jsonl",
    ):
        _place("{}\n", stray)
    _chat(root, f"{'a' * 8}/child.jsonl", FIXTURES / "gemini_session.jsonl")

    found = [p.relative_to(root).as_posix() for p in _adapter(root).discover_sessions()]

    agy = "antigravity-cli/brain/{}/.system_generated/logs/transcript_full.jsonl"
    assert found == [
        *(agy.format(i) for i in (MAIN, SCRIPTED, CHILD, SCRIPTED_CHILD)),
        "tmp/demo-app/chats/session-2026-01-06T09-00-aaaaaaaa.jsonl",
        "tmp/demo-app/chats/session-2026-01-04T08-00-bbbbbbbb.json",
        "tmp/demo-app/chats/aaaaaaaa/child.jsonl",
    ]


def test_resumed_legacy_conversation_is_read_from_its_jsonl_twin(root: Path):
    """An old .json conversation that was resumed is discovered once."""
    twin = _chat(root, "session-2026-01-04T08-00-bbbbbbbb.jsonl", FIXTURES / "gemini_session.jsonl")
    legacy = [p for p in _adapter(root).discover_sessions() if "bbbbbbbb" in p.name]
    assert legacy == [twin]


def test_gemini_cli_home_adds_a_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """GEMINI_CLI_HOME conversations are found next to the default folder."""
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path / "alt"))
    roots = GeminiCliAdapter().session_store_path
    assert roots == [Path.home() / ".gemini", tmp_path / "alt" / ".gemini"]


# ── Antigravity CLI ────────────────────────────────────────────────────


def test_agy_prompt_drops_text_the_tool_added(root: Path):
    """Only the typed request shows as a user prompt; mid-session notices do not."""
    assert _prompts(_records(root, _agy(root, MAIN))) == ["Read notes.txt and run the tests."]


def test_agy_results_pair_with_their_calls_in_order(root: Path):
    """Each tool result belongs to its own call, and a failed one is marked."""
    records = _records(root, _agy(root, MAIN))
    calls = {b["id"]: b["name"] for b in _blocks(records, "tool_use")}
    results = [
        (calls[b["tool_use_id"]], b["content"], b["is_error"])
        for b in _blocks(records, "tool_result")
    ]
    assert results == [
        ("read_file", "hello world", False),
        ("run_command", "exit status 2", True),
    ]


def test_agy_tokens_are_taken_as_recorded(root: Path):
    """Antigravity CLI input already excludes cache reads."""
    assert compute_token_totals(_records(root, _agy(root, MAIN))) == {
        "input": 1300, "cache_creation": 0, "cache_read": 900, "output": 100,
    }


def test_agy_subagent_prompt_is_its_opening_message(root: Path):
    """A helper conversation shows the task its parent handed over."""
    path = _agy(root, CHILD, FIXTURES / "agy_subagent.jsonl")
    assert _adapter(root).is_subagent(path) is True
    assert _adapter(root).is_subagent(_agy(root, MAIN)) is False
    assert _prompts(_records(root, path)) == ["Read notes.txt and report back."]


@pytest.mark.parametrize(
    ("conversation", "expected"),
    [(MAIN, False), (CHILD, False), (SCRIPTED, True), (SCRIPTED_CHILD, True)],
)
def test_agy_scripted_runs_are_headless(root: Path, conversation: str, expected: bool):
    """`agy -p` runs and their sub-agents are automated; hands-on ones are not."""
    adapter = _adapter(root)
    path = next(p for p in adapter.discover_sessions() if conversation in p.as_posix())
    records = adapter.normalize_records(adapter.load_records(path))
    assert adapter.is_headless_session(records) is expected


@pytest.mark.parametrize("database", ["missing", "damaged", "no row"])
def test_agy_conversation_imports_without_its_database_row(tmp_path: Path, database: str):
    """The transcript still imports, under a generic project, when metadata is unreadable."""
    root = tmp_path / ".gemini"
    path = _agy(root, MAIN)
    if database == "damaged":
        _place("not a database", root / "antigravity-cli" / "conversation_summaries.db")
    elif database == "no row":
        _summaries(root, [])
    adapter = _adapter(root)
    records = adapter.normalize_records(adapter.load_records(path))
    assert adapter.derive_project_slug(path) == "antigravity-cli"
    assert adapter.assigned_session_name(path, records) is None
    assert adapter.is_headless_session(records) is False
    assert len(_prompts(records)) == 1


# ── Gemini CLI ─────────────────────────────────────────────────────────


def test_gemini_replay_shows_the_final_version_once(root: Path):
    """Undone, repeated, context and notice messages do not reach the page."""
    path = root / "tmp" / "demo-app" / "chats" / "session-2026-01-06T09-00-aaaaaaaa.jsonl"
    records = _records(root, path)
    assert _prompts(records) == ["Please read notes.txt"]
    assert [b["text"] for b in _blocks(records, "text")] == [
        "Reading the file now.",
        "It says hello world.",
    ]
    assert [b["name"] for b in _blocks(records, "tool_use")] == ["read_file"]
    assert [b["content"] for b in _blocks(records, "tool_result")] == ["hello world\n"]


def test_gemini_tokens_count_undone_replies_and_split_cache(root: Path):
    """Cached input counts once, thinking is output, and an undone reply was still spent."""
    path = root / "tmp" / "demo-app" / "chats" / "session-2026-01-06T09-00-aaaaaaaa.jsonl"
    assert compute_token_totals(_records(root, path)) == {
        "input": 400 + 800 + 205, "cache_creation": 0, "cache_read": 200 + 900, "output": 10 + 80 + 20,
    }


def test_gemini_patch_edits_removes_and_reorders(root: Path):
    """A $patch record changes text and tool results, drops messages, and sets their order."""
    call = {"id": "c", "name": "ls", "args": {}, "status": "success", "result": "old"}
    path = _chat(
        root,
        "session-patched.jsonl",
        _jsonl(
            {"sessionId": "s", "projectHash": "h"},
            {"id": "a", "type": "user", "content": "first"},
            {"id": "b", "type": "gemini", "content": "dropped"},
            {"id": "c1", "type": "gemini", "content": "listing", "toolCalls": [call]},
            {"id": "d", "type": "user", "content": "second"},
            {
                "$patch": {
                    "updates": [
                        {"id": "a", "content": [{"text": "edited"}]},
                        {"id": "c1", "toolCalls": [{"id": "c", "result": "new"}]},
                    ],
                    "removeIds": ["b"],
                    "orderIds": ["d", "a"],
                }
            },
        ),
    )
    records = _records(root, path)
    assert _prompts(records) == ["second", "edited"]
    assert [b["text"] for b in _blocks(records, "text")] == ["listing"]
    assert [b["content"] for b in _blocks(records, "tool_result")] == ["new"]


def test_gemini_prompt_shows_what_was_typed_not_the_expanded_file(root: Path):
    """An @file prompt keeps the typed text instead of the file it pulled in."""
    path = _chat(
        root,
        "session-display.jsonl",
        _jsonl(
            {"sessionId": "s", "projectHash": "h"},
            {
                "id": "a", "type": "user",
                "content": [{"text": "Explain @notes.txt"}, {"text": "--- file body ---"}],
                "displayContent": [{"text": "Explain @notes.txt"}],
            },
        ),
    )
    assert _prompts(_records(root, path)) == ["Explain @notes.txt"]


def test_gemini_legacy_document_has_no_invented_tokens(root: Path):
    """The older single-document form imports; absent tokens stay absent."""
    path = root / "tmp" / "demo-app" / "chats" / "session-2026-01-04T08-00-bbbbbbbb.json"
    records = _records(root, path)
    assert _prompts(records) == ["What does this project do?"]
    assert not any("usage" in r.get("message", {}) for r in records)


def test_gemini_project_comes_from_the_recorded_folder(root: Path):
    """The working folder names the project; a bare hash folder does not."""
    adapter = _adapter(root)
    source = FIXTURES / "gemini_session.jsonl"
    recorded = root / "tmp" / "demo-app" / "chats" / "session-2026-01-06T09-00-aaaaaaaa.jsonl"
    assert adapter.derive_project_slug(recorded) == "demo-app"
    assert adapter.derive_project_slug(_chat(root, "session-a.jsonl", source, "side")) == "side"
    assert adapter.derive_project_slug(_chat(root, "session-a.jsonl", source, "f" * 64)) == "gemini-cli"


def test_gemini_subagent_sits_in_its_parents_folder(root: Path):
    """Only a conversation inside chats/<parent-id>/ is a sub-agent."""
    adapter = _adapter(root)
    source = FIXTURES / "gemini_session.jsonl"
    child = _chat(root, "aaaaaaaa-parent/child.jsonl", source)
    assert adapter.is_subagent(child) is True
    assert adapter.derive_project_slug(child) == "demo-app"
    assert adapter.is_subagent(_chat(root, "session-b.jsonl", source, "subagents")) is False


# ── sync ───────────────────────────────────────────────────────────────


@pytest.fixture
def sync(root: Path, tmp_path: Path):
    """Run a default-filter Gemini sync into a throwaway vault and return its raw folder."""
    config = tmp_path / "sessions_config.json"
    config.write_text(json.dumps({"adapters": {"gemini_cli": {"roots": [str(root)]}}}), encoding="utf-8")
    out = tmp_path / "vault" / "raw" / "sessions"
    out.mkdir(parents=True)
    (tmp_path / "vault" / "site").mkdir()
    discover_all()

    def run(**kwargs: Any) -> Path:
        code = convert_all(
            adapters=["gemini_cli"], out_dir=out, state_file=tmp_path / "state.json",
            config_file=config, fail_on_errors=True, **kwargs,
        )
        run.code = code
        return out

    return run


def test_sync_writes_one_page_per_conversation_and_no_duplicates(sync):
    """Default sync yields the expected pages, skips scripted runs, and is repeatable."""
    out = sync()
    assert sync.code == 0
    expected = {p.name: p.read_text(encoding="utf-8") for p in SNAPSHOTS.glob("*.md")}
    assert len(expected) == 4
    assert {p.name: p.read_text(encoding="utf-8") for p in out.glob("*.md")} == expected
    for again in ({}, {"force": True}):
        sync(**again)
        assert sync.code == 0
        assert {p.name for p in out.glob("*.md")} == set(expected)


def test_sync_records_tokens_under_the_gemini_agent(sync):
    """The usage file counts both tools as one agent, scripted runs included."""
    usage = load_session_tokens(sync().parents[1])
    # MAIN + SCRIPTED (2300 each), two sub-agents (520 each), one Gemini CLI session (2615).
    assert set(usage["by_agent"]) == {"gemini_cli"}
    assert usage["by_agent"]["gemini_cli"]["totals"]["sum"] == 2 * 2300 + 2 * 520 + 2615


@pytest.mark.parametrize("tool", ["agy", "gemini"])
def test_sync_skips_abandoned_conversations_quietly(sync, root: Path, tool: str):
    """A conversation left before any prompt gives neither a page nor an error."""
    if tool == "agy":
        _agy(root, "55555555", _jsonl({"step_index": 0, "type": "SYSTEM_MESSAGE", "content": "content=hi"}))
    else:
        context = {"id": "c", "type": "user", "content": "<session_context>x</session_context>"}
        _chat(root, "session-left.jsonl", _jsonl({"sessionId": "s", "projectHash": "h"}, context))
    out = sync()
    assert sync.code == 0
    assert len(list(out.glob("*.md"))) == 4


@pytest.mark.parametrize(
    ("tool", "text"),
    [
        ("agy", "not json\n"),
        ("agy", '{"kind": "something new"}\n'),
        ("jsonl", '{"entry": "something new"}\n'),
        ("json", '{"sessionId": "s", '),
        ("json", '{"sessionId": "s", "messages": [{"id": "1", "type": "future"}]}'),
    ],
)
def test_sync_reports_unrecognised_files(sync, root: Path, capsys, tool: str, text: str):
    """A damaged or unknown file is an error, never a silent skip."""
    if tool == "agy":
        _agy(root, "55555555", text)
    else:
        _chat(root, f"session-bad.{tool}", text)
    sync()
    assert sync.code == 1
    assert "gemini_cli" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("tool", "text"),
    [
        ("agy", '{"step_index": 0, "type": "PLANNER_RESPONSE", "content": "hi", "tool_calls": 1}'),
        (
            "agy",
            '{"step_index": 0, "type": "PLANNER_RESPONSE", "tool_calls": [{"name": "x"}]}\n'
            '{"step_index": 1, "type": "GENERIC", "status": {}}',
        ),
        (
            "jsonl",
            '{"sessionId": "s", "projectHash": "p"}\n{"id": "1", "type": "user", "content": "hi"}\n'
            '{"$patch": {"id": {}, "orderIds": [{}], "removeIds": [{}]}}',
        ),
        (
            "json",
            '{"sessionId": "s", "messages": [{"id": "1", "type": "gemini", '
            '"toolCalls": [{"id": "c", "status": {}, "result": "r"}]}]}',
        ),
    ],
)
def test_unexpected_field_types_do_not_lose_the_conversation(root: Path, tool: str, text: str):
    path = _agy(root, "55555555", text) if tool == "agy" else _chat(root, f"session-odd.{tool}", text)
    assert _records(root, path)


def test_sync_reports_a_file_the_importer_cannot_handle_and_goes_on(
    sync, capsys, monkeypatch: pytest.MonkeyPatch
):
    normalize = GeminiCliAdapter.normalize_records

    def fail_on_main(self: GeminiCliAdapter, records: list[dict[str, Any]]):
        if records[0]["id"] == MAIN:
            raise TypeError("unhashable type")
        return normalize(self, records)

    monkeypatch.setattr(GeminiCliAdapter, "normalize_records", fail_on_main)
    out = sync()
    assert sync.code == 1
    assert capsys.readouterr().err.count("TypeError: unhashable type") == 1
    assert len(list(out.glob("*.md"))) == len(list(SNAPSHOTS.glob("*.md"))) - 1


@pytest.mark.parametrize("folder", ["session-evil.jsonl", "aaaaaaaa/evil.jsonl"])
@pytest.mark.parametrize("session_id", ["/../../x", "../../zz", "..\\..\\zz"])
def test_sync_keeps_a_crafted_session_id_inside_raw_sessions(
    sync, root: Path, folder: str, session_id: str
):
    _chat(root, folder, _jsonl(
        {"sessionId": session_id, "projectHash": "p", "startTime": "2026-01-09T08:00:00Z"},
        {"id": "1", "timestamp": "2026-01-09T08:00:00Z", "type": "user", "content": "hi"},
    ), project="evil")
    out = sync()
    pages = [p for p in out.parents[1].rglob("*.md") if "2026-01-09" in p.read_text(encoding="utf-8")]
    assert [p.parent for p in pages] == [out]
    assert pages[0].name.startswith("2026-01-09T08-00-evil-")


def test_gemini_folder_name_is_cleaned_when_no_project_root_is_recorded(root: Path):
    path = _chat(root, "session-x.jsonl", "{}", project='My "Proj')
    assert _adapter(root).derive_project_slug(path) == "my-proj"


def test_token_migration_matches_an_agy_subagent_page(sync, root: Path):
    """Every agy transcript shares a filename, so the page is found by its recorded id."""
    out = sync()
    page = next(p for p in out.glob("*-subagent-*.md") if CHILD[:8] in p.name)
    text = page.read_text(encoding="utf-8")
    right = next(line for line in text.splitlines() if line.startswith("token_totals:"))
    wrong = 'token_totals: {"input": 1, "cache_creation": 0, "cache_read": 0, "output": 1}'
    page.write_text(text.replace(right, wrong), encoding="utf-8")
    config = {"adapters": {"gemini_cli": {"roots": [str(root)]}}}
    run_migration(vault=out.parents[1], config=config, adapters=["gemini_cli"])
    assert right in page.read_text(encoding="utf-8")


# ── stamps left by an older reader (#482) ──────────────────────────────


def _old_reader_state(root: Path, state_file: Path) -> None:
    """Write state as the previous importer left it: Antigravity files stamped, no page made."""
    refs = [r for r in _adapter(root).discover_session_refs() if "antigravity-cli" in r.key]
    record = {
        "last_checked": "2026-01-08T00:00:00Z", "last_import": "2026-01-08T00:00:00Z",
        "newest_source": "2026-01-07T00:00:00Z", "candidates": len(refs), "failed": 0,
    }
    state_file.write_text(json.dumps({"sync": {
        "files": {f"gemini_cli::{r.key}": mtime_to_iso(r.mtime) for r in refs},
        "adapters": {"gemini_cli": record},
    }}), encoding="utf-8")


def _gemini_counters(state_file: Path) -> dict[str, int]:
    return json.loads(state_file.read_text(encoding="utf-8"))["sync"]["counters"]["gemini_cli"]


def _main_pages(out: Path) -> list[Path]:
    return [p for p in out.glob("*.md") if MAIN[:8] in p.name and "-subagent-" not in p.name]


def test_sync_imports_conversations_an_older_reader_only_stamped(sync, root: Path, tmp_path: Path):
    """Old stamps are ignored once: the next sync makes the page, the one after skips it."""
    state_file = tmp_path / "state.json"
    _old_reader_state(root, state_file)

    out = sync()
    assert len(_main_pages(out)) == 1

    sync()
    counters = _gemini_counters(state_file)
    assert counters["converted"] == 0
    assert counters["unchanged"] == counters["discovered"] > 0


def test_healing_waits_for_an_enabled_adapter_and_runs_once(sync, root: Path, tmp_path: Path):
    """A full sync with Gemini disabled neither uses up nor re-arms the one-time re-read."""
    state_file, config = tmp_path / "state.json", tmp_path / "sessions_config.json"
    out = tmp_path / "vault" / "raw" / "sessions"
    # A second agent keeps the full sync running while Gemini is off.
    _place(REPO_ROOT / "tests" / "fixtures" / "codex_token_count_session.jsonl",
           Path.home() / ".codex" / "sessions" / "rollout-one.jsonl")
    enabled = json.loads(config.read_text(encoding="utf-8"))
    disabled = {"adapters": {"gemini_cli": {**enabled["adapters"]["gemini_cli"], "enabled": False}}}

    def full_sync(settings: dict[str, Any]) -> None:
        config.write_text(json.dumps(settings), encoding="utf-8")
        assert convert_all(out_dir=out, state_file=state_file, config_file=config) == 0

    _old_reader_state(root, state_file)
    full_sync(disabled)
    assert _main_pages(out) == []
    full_sync(enabled)
    assert len(_main_pages(out)) == 1

    full_sync(disabled)
    full_sync(enabled)
    assert _gemini_counters(state_file)["converted"] == 0
