"""Issue #440: preserve Claude Code project names on import and migrate old vaults."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

import pytest

from llmwiki import convert, migrate_claude_project_slugs, usage
from llmwiki._frontmatter import parse_frontmatter
from llmwiki.cli import build_parser
from llmwiki.lint import load_pages, run_lint
from llmwiki.state_store import read_state, update_state
from llmwiki.trace import trace_page

OLD = "-2025"
DATE = "2026-04-16"
STARTED = f"{DATE}T10-00"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _legacy_raw(vault: Path, name: str, folder: str, *, tags: str = "claude-code") -> Path:
    rel = f"raw/sessions/{STARTED}-{OLD}-{name}.md"
    return _write(vault / rel, (
        f'---\ntitle: "Session {name}"\ntype: source\ntags: [{tags}, session-transcript]\n'
        f"date: {DATE}\nsource_file: {rel}\nsessionId: {name}\nslug: {name}\n"
        f"project: {OLD}\ncwd: /home/USER/Docs/{folder}\n---\n\n"
        f"## Transcript\n\nThese are the original messages for {name}.\n"
    ))


def _legacy_source(vault: Path, raw: Path, stem: str) -> Path:
    return _write(vault / f"wiki/sources/{OLD}/{stem}.md", (
        f'---\ntitle: "{stem}"\ntype: source\nproject: {OLD}\n'
        f"source_file: {raw.relative_to(vault).as_posix()}\n---\n\n"
        "## Summary\n\nKeep the existing summary.\n"
    ))


def _migrate(vault: Path, *options: str) -> int:
    args = build_parser().parse_args(["migrate", "claude-project-slugs", "--vault", str(vault), *options])
    return args.func(args)


def _seed_origin(home: Path, session: str, cwd: str | None, *, slug: str | None = None) -> Path:
    path = cwd or "/home/USER/Docs/Файлы 2025"
    encoded = re.sub(r"[^A-Za-z0-9]", "-", path)
    record = {
        "type": "user", "sessionId": session, "slug": slug or session,
        "timestamp": f"{DATE}T10:00:00Z",
        "message": {"role": "user", "content": "Review the project."},
    }
    if cwd is not None:
        record["cwd"] = cwd
    return _write(home / ".claude" / "projects" / encoded / f"{session}.jsonl", json.dumps(record) + "\n")


def _sync(vault: Path, **options) -> None:
    convert.discover_adapters()
    convert.convert_all(
        adapters=["claude_code"], out_dir=vault / "raw" / "sessions",
        state_file=vault / "llmwiki-state.json", include_current=True, **options,
    )


def test_sync_and_mcp_agree_on_native_names_without_renaming_ascii(
    tmp_path: Path, settings_sandbox,
) -> None:
    vault = tmp_path / "vault"
    cases = {
        "report": ("/home/USER/Docs/Отчёт 2025", "отчёт-2025"),
        "notes": ("/home/USER/Docs/Планы на осень 2025", "планы-на-осень-2025"),
        "ascii": ("/home/USER/code/webapp", "code-webapp"),
        "missing": (None, OLD),
    }
    for session, (cwd, _) in cases.items():
        _seed_origin(settings_sandbox.home, session, cwd)
    _sync(vault, project="отчёт-2025")
    assert [p.name for p in (vault / "raw" / "sessions").glob("*.md")] == [
        f"{STARTED}-отчёт-2025-report.md",
    ]
    _sync(vault)
    files = list((vault / "raw" / "sessions").glob("*.md"))
    assert len(files) == 4
    for path in files:
        meta, _ = parse_frontmatter(path.read_text())
        cwd, expected = cases[meta["sessionId"]]
        assert meta["project"] == expected
        assert meta["source_file"] == path.relative_to(vault).as_posix()
        if cwd:
            assert usage.resolve_caller({}, env={"CLAUDE_PROJECT_DIR": cwd})[0] == expected
            assert usage.resolve_caller({}, env={}, client_roots=[f"file://{quote(cwd)}"])[0] == expected



def test_sync_preserves_username_redaction(tmp_path: Path, settings_sandbox) -> None:
    vault = tmp_path / "vault"
    _seed_origin(settings_sandbox.home, "report", "/home/Демо/app")
    config = _write(tmp_path / "sessions.json", json.dumps({
        "redaction": {"redact_username": True, "real_username": "Демо"},
    }))
    _sync(vault, config_file=config, fail_on_errors=True)
    (raw,) = (vault / "raw" / "sessions").glob("*.md")
    assert "демо" not in raw.name.casefold()
    meta, _ = parse_frontmatter(raw.read_text())
    assert "демо" not in meta["project"].casefold()
    assert meta["cwd"] == "/home/USER/app"


@pytest.mark.parametrize("project", [OLD, "отчёт-2025"])
def test_sync_honors_legacy_and_recovered_project_exclusions(
    tmp_path: Path, settings_sandbox, project: str,
) -> None:
    vault = tmp_path / "vault"
    _seed_origin(settings_sandbox.home, "report", "/home/USER/Docs/Отчёт 2025")
    _seed_origin(settings_sandbox.home, "control", "/home/USER/code/other")
    ignore = _write(vault / ".llmwikiignore", f"{project}/\n")
    _sync(vault, ignore_file=ignore, fail_on_errors=True)
    assert [raw.name for raw in (vault / "raw" / "sessions").glob("*.md")] == [
        f"{STARTED}-code-other-control.md",
    ]


def test_long_filenames_match_between_migration_and_sync(tmp_path: Path, settings_sandbox) -> None:
    vault = tmp_path / "vault"
    folder = "長" * 60 + " 2025"
    cwd = f"/home/USER/Docs/{folder}"
    slug = "summary-" + "a" * 112
    legacy = _legacy_raw(vault, slug, folder)
    # The raw fixture uses the same transcript id as the saved origin.
    _seed_origin(settings_sandbox.home, slug, cwd)
    _seed_origin(settings_sandbox.home, "other", cwd, slug=slug)
    assert _migrate(vault) == 0
    assert not legacy.exists()
    (migrated,) = legacy.parent.glob("*.md")
    assert len(migrated.name.encode()) <= 255
    _sync(vault, fail_on_errors=True)
    paths = list(legacy.parent.glob("*.md"))
    assert len(paths) == 2
    assert migrated in paths
    for path in paths:
        assert len(path.with_suffix(".html").name.encode()) <= 255
        meta, _ = parse_frontmatter(path.read_text())
        assert meta["source_file"] == path.relative_to(vault).as_posix()
    args = build_parser().parse_args(["build", "--vault", str(vault)])
    assert args.func(args) == 0
    assert {p.name for p in (vault / "site" / "sessions").rglob("*.html")} >= {
        path.with_suffix(".html").name for path in paths
    }


def test_migration_qualifies_references_when_another_project_shares_the_basename(tmp_path: Path) -> None:
    raw = _legacy_raw(tmp_path, "report", "Отчёт 2025")
    source = _legacy_source(tmp_path, raw, "old-report")
    other = _write(tmp_path / f"wiki/sources/another/{DATE}-report.md", "Unrelated summary.\n")
    entity = _write(tmp_path / "wiki/entities/Example.md", (
        "---\ntitle: Example\ntype: entity\nsources: old-report\n---\n\n"
        "[[old-report#Summary|Report]]\n"
    ))
    assert _migrate(tmp_path) == 0
    assert not source.exists()
    assert other.read_text() == "Unrelated summary.\n"
    migrated = tmp_path / f"wiki/sources/отчёт-2025/{DATE}-report.md"
    assert migrated.is_file()
    assert f"sources: отчёт-2025/{DATE}-report" in entity.read_text()
    assert f"[Report](../sources/{quote('отчёт-2025')}/{DATE}-report.md#Summary)" in entity.read_text()
    trace = trace_page(tmp_path, "wiki/entities/Example.md")
    assert any(hop.location == migrated.relative_to(tmp_path).as_posix() and hop.status == "ok" for hop in trace.hops)


def test_migration_updates_relative_markdown_links_and_scalar_sources(tmp_path: Path) -> None:
    raw = _legacy_raw(tmp_path, "report", "Отчёт 2025")
    source = _legacy_source(tmp_path, raw, "old-report")
    overview = _write(tmp_path / "wiki/overview.md", (
        '---\ntitle: Overview\nsources: "old-report, notes"\n---\n\n'
        f"[summary](sources/{OLD}/old-report.md?view=full#Summary)\n"
        f"[raw](../{raw.relative_to(tmp_path).as_posix()})\n"
        f"[external](https://example.test/sources/{OLD}/old-report.md)\n"
    ))
    with source.open("a", encoding="utf-8") as page:
        page.write("[unmoved file](notes.md)\n")
    _write(source.with_name("notes.md"), "---\ntitle: Notes\ntype: source\n---\n\nUnmoved notes.\n")
    assert _migrate(tmp_path) == 0
    migrated = tmp_path / f"wiki/sources/отчёт-2025/{DATE}-report.md"
    text = overview.read_text()
    assert f'sources: "{DATE}-report, notes"' in text
    assert f"[summary](sources/отчёт-2025/{DATE}-report.md?view=full#Summary)" in text
    assert f"[raw](../raw/sessions/{STARTED}-отчёт-2025-report.md)" in text
    assert f"[external](https://example.test/sources/{OLD}/old-report.md)" in text
    assert f"[unmoved file](../{OLD}/notes.md)" in migrated.read_text()
    trace = trace_page(tmp_path, "wiki/overview.md")
    assert [(hop.location, hop.status) for hop in trace.hops if hop.role == "source"] == [
        (migrated.relative_to(tmp_path).as_posix(), "ok"),
        (f"wiki/sources/{OLD}/notes.md", "ok"),
    ]

def test_migration_splits_a_collision_and_preserves_existing_notes(tmp_path: Path, capsys) -> None:
    vault = tmp_path
    report = _legacy_raw(vault, "report", "Отчёт 2025")
    notes = _legacy_raw(vault, "notes", "Тетрадь 2025")
    untouched = _legacy_raw(vault, "other", "Другой 2025", tags="codex-cli")
    source = _legacy_source(vault, report, "old-report")
    notes_source = _legacy_source(vault, notes, f"{DATE}-notes")
    profile = _write(vault / f"wiki/projects/{OLD}.md", (
        f'---\ntitle: "Original project"\ntype: project\nproject: {OLD}\n---\n\n'
        "These notes cover both projects.\n"
    ))
    entity = _write(vault / "wiki/entities/Example.md", (
        "---\ntitle: Example\ntype: entity\nsources:\n  - old-report\n---\n\n"
        f"[[sources/{OLD}/old-report.md#Summary|Report]] and [[{OLD}|Project notes]].\n"
    ))
    index = _write(vault / "wiki/index.md", (
        f"# Wiki\n\n## Sources (1)\n- [Summary](sources/{OLD}/old-report.md) — Keep this description\n"
    ))
    stamp = "2026-04-17T10:00:00.000000Z"
    old_key = report.name
    update_state(lambda state: state["synth"]["files"].update({old_key: stamp}) or state, vault)
    old_mtime = report.stat().st_mtime_ns
    before = {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}

    assert _migrate(vault, "--dry-run") == 0
    assert "Would migrate 2 Claude Code sessions." in capsys.readouterr().out
    assert before == {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}
    assert _migrate(vault) == 0
    assert not any(p.exists() for p in (report, notes, source, notes_source))
    assert untouched.read_bytes() == before[untouched]
    for project, session in (("отчёт-2025", "report"), ("тетрадь-2025", "notes")):
        raw = vault / f"raw/sessions/{STARTED}-{project}-{session}.md"
        page = vault / f"wiki/sources/{project}/{DATE}-{session}.md"
        assert f"project: {project}" in raw.read_text()
        assert f"source_file: {raw.relative_to(vault).as_posix()}" in page.read_text()
        assert "Keep the existing summary." in page.read_text()
        assert (vault / f"wiki/projects/{project}.md").exists()
    new_key = f"{STARTED}-отчёт-2025-report.md"
    assert (vault / "raw/sessions" / new_key).stat().st_mtime_ns == old_mtime
    state = read_state(vault)["synth"]["files"]
    assert old_key not in state
    assert state[new_key] == stamp
    assert "These notes cover both projects." in profile.read_text()
    assert "[[отчёт-2025]]" in profile.read_text()
    assert "[[тетрадь-2025]]" in profile.read_text()
    assert f"- {DATE}-report" in entity.read_text()
    assert f"[[{DATE}-report#Summary|Report]]" in entity.read_text()
    assert f"[[{OLD}|Project notes]]" in entity.read_text()
    assert "Keep this description" in index.read_text()
    outcome = run_lint(load_pages(vault / "wiki"), selected=["link_integrity", "provenance_integrity"])
    assert outcome.issues == []

    after = {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}
    assert _migrate(vault) == 0
    assert "No Claude Code project slugs to migrate." in capsys.readouterr().out
    assert after == {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}


def test_resumed_session_stays_single_before_and_after_migration(tmp_path: Path, settings_sandbox) -> None:
    vault = tmp_path / "vault"
    _seed_origin(settings_sandbox.home, "report", "/home/USER/Docs/Отчёт 2025")
    raw = _legacy_raw(vault, "report", "Отчёт 2025")
    profile = _write(vault / f"wiki/projects/{OLD}.md", (
        f'---\ntitle: "{OLD}"\ntype: project\nproject: {OLD}\n---\n\n# {OLD}\n\nCurated notes.\n'
    ))
    overview = _write(vault / "wiki/overview.md", "[[2025#Notes|My work]]\n")
    _sync(vault)
    assert list(raw.parent.glob("*.md")) == [raw]
    assert "Review the project." in raw.read_text()
    assert _migrate(vault) == 0
    assert not profile.exists()
    updated_profile = vault / "wiki/projects/отчёт-2025.md"
    assert "# отчёт-2025\n\nCurated notes." in updated_profile.read_text()
    assert overview.read_text() == "[[отчёт-2025#Notes|My work]]\n"
    _sync(vault, force=True)
    assert [p.name for p in raw.parent.glob("*.md")] == [f"{STARTED}-отчёт-2025-report.md"]


@pytest.mark.parametrize("dry_run", [True, False])
def test_migration_refuses_destination_conflicts(tmp_path: Path, capsys, dry_run: bool) -> None:
    vault = tmp_path
    original = _legacy_raw(vault, "report", "Отчёт 2025")
    target = _write(vault / f"raw/sessions/{STARTED}-отчёт-2025-report.md", "Other session.")
    before = original.read_bytes()
    assert _migrate(vault, *(["--dry-run"] if dry_run else [])) == 1
    assert "destination already exists" in capsys.readouterr().err
    assert original.read_bytes() == before
    assert target.read_text() == "Other session."


def test_migration_restores_originals_if_apply_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    vault = tmp_path
    raw = _legacy_raw(vault, "report", "Отчёт 2025")
    _legacy_source(vault, raw, "old-report")
    before = {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}

    def fail_refresh(**_kwargs) -> None:
        raise OSError("simulated refresh write failure")

    with monkeypatch.context() as patcher:
        patcher.setattr(migrate_claude_project_slugs, "refresh_synth_pending", fail_refresh)
        assert _migrate(vault) == 1
    assert "simulated refresh write failure" in capsys.readouterr().err
    # The state store may leave its empty lock file after acquiring the lock.
    after = {p: p.read_bytes() for p in vault.rglob("*") if p.is_file() and p.suffix != ".lock"}
    assert after == before
    assert _migrate(vault) == 0
