"""install-agent-kit copies packaged commands and skills into --dest (#109).

# @layer: unit
# @spec: 008-make-product-explain-itself
# @regression
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from llmwiki import PACKAGE_ROOT, REPO_ROOT, __version__, install_agent_kit
from llmwiki._frontmatter import parse_frontmatter
from llmwiki.agent_kit import COMMANDS_DIR, RETIRED_PATHS, SKILLS_DIR
from llmwiki.cli import build_parser
from llmwiki.install_agent_kit import MANIFEST_NAME, kit_files, run_install

KIT_COMMAND = "wiki-sync.md"
KIT_SKILL = Path("llmwiki-sync") / "SKILL.md"


def _snapshot(root: Path) -> dict[str, bytes]:
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# ─── Kit on disk ──────────────────────────────────────────────────────


def test_kit_ships_slash_commands_and_skills() -> None:
    assert COMMANDS_DIR.is_dir()
    assert (COMMANDS_DIR / KIT_COMMAND).is_file()
    assert not (COMMANDS_DIR / "wiki-serve.md").exists()
    assert (SKILLS_DIR / KIT_SKILL).is_file()
    assert (SKILLS_DIR / "llmwiki-all" / "SKILL.md").is_file()
    assert not (SKILLS_DIR / "wiki-add").exists()
    names = {rel for rel, _src in kit_files()}
    assert f"commands/{KIT_COMMAND}" in names
    assert f"skills/{KIT_SKILL.as_posix()}" in names
    assert not any(rel.startswith("skills/docs-that-work") for rel in names)


def test_contributor_commands_stay_in_dot_claude() -> None:
    contrib = REPO_ROOT / ".claude" / "commands"
    assert (contrib / "fix-bug.md").is_file()
    assert (contrib / "implement-feature.md").is_file()
    assert not (contrib / "wiki-sync.md").exists()
    skills = REPO_ROOT / ".claude" / "skills"
    assert (skills / "docs-that-work" / "SKILL.md").is_file()
    assert not (skills / "llmwiki-sync").exists()


# ─── Writes ───────────────────────────────────────────────────────────


def test_install_writes_commands_and_skills(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    report = run_install(dest=dest)

    assert report["errors"] == []
    assert report["changed"] is True
    assert report["backed_up"] == []
    assert report["unchanged"] == []
    written = set(report["written"])
    assert f"commands/{KIT_COMMAND}" in written
    assert f"skills/{KIT_SKILL.as_posix()}" in written
    assert (dest / "commands" / KIT_COMMAND).is_file()
    assert (dest / "skills" / KIT_SKILL).is_file()
    assert (dest / "commands" / KIT_COMMAND).read_bytes() == (
        COMMANDS_DIR / KIT_COMMAND
    ).read_bytes()


def test_cli_writes_to_dest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dest = tmp_path / "claude"
    args = build_parser().parse_args(
        ["install-agent-kit", "--dest", str(dest)]
    )

    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert f"commands/{KIT_COMMAND}" in out
    assert "wrote" in out
    assert (dest / "commands" / KIT_COMMAND).is_file()
    assert (dest / "skills" / "llmwiki-all" / "SKILL.md").is_file()


def test_cli_requires_dest() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["install-agent-kit"])


def test_installed_recall_skill_searches_with_tools_and_never_logs(tmp_path: Path) -> None:
    """A lookup goes through the MCP tools and leaves the vault log alone;
    only the explicit ``/wiki-query`` command records the question."""
    run_install(dest=tmp_path)
    skill = (tmp_path / "skills" / "llmwiki-query" / "SKILL.md").read_text(encoding="utf-8")
    command = (tmp_path / "commands" / "wiki-query.md").read_text(encoding="utf-8")

    for text in (skill, command):
        assert "wiki_search" in text
        assert "wiki_read_page" in text
        assert "`<vault>/wiki/syntheses/<slug>.md`" in text
        assert "resolve the vault" in text
        assert "Never create `wiki/` in the current project" in text
    assert "log.md" not in skill
    assert "Append to `<vault>/wiki/log.md`" in command
    assert "## [YYYY-MM-DD] query | <short question>" in command


def test_recall_skill_description_fits_the_agent_skills_limit() -> None:
    meta, _body = parse_frontmatter(
        (SKILLS_DIR / "llmwiki-query" / "SKILL.md").read_text(encoding="utf-8")
    )
    assert meta["name"] == "llmwiki-query"
    assert 0 < len(meta["description"]) <= 1024


# ─── Conflict / identical / dry-run ───────────────────────────────────


def test_conflicting_file_writes_bak_and_report(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    target = dest / "commands" / KIT_COMMAND
    target.parent.mkdir(parents=True)
    target.write_text("user customisation\n", encoding="utf-8")

    report = run_install(dest=dest)

    assert f"commands/{KIT_COMMAND}.bak" in report["backed_up"]
    assert f"commands/{KIT_COMMAND}" in report["written"]
    bak = dest / "commands" / f"{KIT_COMMAND}.bak"
    assert bak.is_file()
    assert bak.read_text(encoding="utf-8") == "user customisation\n"
    assert target.read_bytes() == (COMMANDS_DIR / KIT_COMMAND).read_bytes()


def test_cli_conflict_reports_bak(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    target = dest / "commands" / KIT_COMMAND
    target.parent.mkdir(parents=True)
    target.write_text("custom\n", encoding="utf-8")
    args = build_parser().parse_args(
        ["install-agent-kit", "--dest", str(dest)]
    )

    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert "backed_up:  1" in out
    assert f"commands/{KIT_COMMAND}.bak" in out
    assert (dest / "commands" / f"{KIT_COMMAND}.bak").is_file()


def test_identical_file_is_a_noop(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    first = run_install(dest=dest)
    assert first["written"]
    before = _snapshot(dest)

    report = run_install(dest=dest)

    assert report["written"] == []
    assert report["backed_up"] == []
    assert report["changed"] is False
    assert f"commands/{KIT_COMMAND}" in report["unchanged"]
    assert _snapshot(dest) == before
    assert not list(dest.rglob("*.bak"))


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    report = run_install(dest=dest, dry_run=True)

    assert report["dry_run"] is True
    assert report["written"]
    assert not dest.exists()
    assert report["errors"] == []


def test_cli_dry_run_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    args = build_parser().parse_args(
        ["install-agent-kit", "--dest", str(dest), "--dry-run"]
    )

    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert "[dry-run]" in out
    assert f"commands/{KIT_COMMAND}" in out
    assert not dest.exists()


def test_dry_run_still_reports_a_conflict(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    target = dest / "commands" / KIT_COMMAND
    target.parent.mkdir(parents=True)
    original = b"keep me\n"
    target.write_bytes(original)

    report = run_install(dest=dest, dry_run=True)

    assert f"commands/{KIT_COMMAND}.bak" in report["backed_up"]
    assert f"commands/{KIT_COMMAND}" in report["written"]
    assert target.read_bytes() == original
    assert not (dest / "commands" / f"{KIT_COMMAND}.bak").exists()


# ─── Distribution content ─────────────────────────────────────────────


def _build_wheel(dist_dir: Path) -> Path:
    """Build a wheel of this checkout. Prefer ``python -m build``.

    The pip fallback must use build isolation: CI's pytest env does not
    install setuptools, so ``--no-build-isolation`` fails with
    ``Cannot import 'setuptools.build_meta'``. Isolation lets pip fetch
    the backend named in ``pyproject.toml``.
    """
    dist_dir.mkdir(parents=True, exist_ok=True)
    build_cmd = [
        sys.executable, "-m", "build", "--wheel", "--outdir", str(dist_dir),
    ]
    pip_cmd = [
        sys.executable, "-m", "pip", "wheel", "--no-deps",
        "-w", str(dist_dir), str(REPO_ROOT),
    ]
    proc = subprocess.run(
        build_cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        proc = subprocess.run(
            pip_cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False,
        )
    assert proc.returncode == 0, (
        "wheel build failed:\n"
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )
    wheels = sorted(dist_dir.glob("*.whl"))
    assert wheels, f"no wheel produced under {dist_dir}"
    return wheels[-1]


def test_wheel_contains_agent_kit_commands_and_skills(tmp_path: Path) -> None:
    # @regression
    """A built wheel must carry the kit — pyproject.toml inspection is not enough."""
    wheel = _build_wheel(tmp_path / "dist")
    with zipfile.ZipFile(wheel) as zf:
        names = set(zf.namelist())
    assert "llmwiki/agent_kit/commands/wiki-sync.md" in names
    assert "llmwiki/agent_kit/commands/wiki-ingest.md" in names
    assert "llmwiki/agent_kit/commands/wiki-query.md" in names
    assert "llmwiki/agent_kit/commands/wiki-all.md" in names
    assert "llmwiki/agent_kit/skills/llmwiki-sync/SKILL.md" in names
    assert "llmwiki/agent_kit/skills/llmwiki-ingest/SKILL.md" in names
    assert "llmwiki/agent_kit/skills/llmwiki-query/SKILL.md" in names
    assert "llmwiki/agent_kit/skills/llmwiki-all/SKILL.md" in names
    assert "llmwiki/agent_kit/commands/wiki-serve.md" not in names
    assert not any("docs-that-work" in n for n in names)
    assert not any(n.startswith("llmwiki/agent_kit/") and n.endswith("wiki-add/SKILL.md") for n in names)


def test_package_data_declares_agent_kit_glob() -> None:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "agent_kit/**/*.md" in text
    assert (PACKAGE_ROOT / "agent_kit" / "commands" / KIT_COMMAND).is_file()


# ─── Pruning retired and dropped paths (#214) ─────────────────────────


RETIRED_COMMAND = "commands/wiki-export-marp.md"
KIT_RELIC = b"# /wiki-export-marp\n\nA revision the kit once shipped.\n"


def _read_manifest(dest: Path) -> dict[str, object]:
    return json.loads((dest / MANIFEST_NAME).read_text(encoding="utf-8"))


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@pytest.fixture
def shipped_relic(monkeypatch: pytest.MonkeyPatch) -> bytes:
    """Treat ``KIT_RELIC`` as a revision the package shipped at RETIRED_COMMAND."""
    monkeypatch.setattr(
        install_agent_kit,
        "RETIRED_PATHS",
        {RETIRED_COMMAND: frozenset({_digest(KIT_RELIC)})},
    )
    return KIT_RELIC


def test_retired_paths_are_not_shipped_by_the_kit() -> None:
    names = {rel for rel, _src in kit_files()}
    assert RETIRED_PATHS
    assert not (names & set(RETIRED_PATHS))


def test_every_retired_path_carries_hex_digests() -> None:
    """The retired list is provenance, so each entry must name real content."""
    for rel, digests in RETIRED_PATHS.items():
        assert rel.startswith(("commands/", "skills/")), rel
        assert digests, rel
        for value in digests:
            assert len(value) == 64, (rel, value)
            assert set(value) <= set("0123456789abcdef"), (rel, value)


def test_retired_command_we_wrote_is_pruned_without_a_backup(
    tmp_path: Path, shipped_relic: bytes
) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    stale = dest / RETIRED_COMMAND
    stale.write_bytes(shipped_relic)

    report = run_install(dest=dest)

    assert report["errors"] == []
    assert report["pruned"] == [RETIRED_COMMAND]
    assert report["kept"] == []
    assert report["changed"] is True
    assert not stale.exists()
    assert not (dest / f"{RETIRED_COMMAND}.bak").exists()
    assert not list(dest.rglob("*.bak"))


def test_users_own_file_at_a_retired_name_survives_and_is_reported(
    tmp_path: Path,
) -> None:
    """B2: name collision is not provenance — an unknown digest is left alone."""
    dest = tmp_path / "agent"
    mine = dest / RETIRED_COMMAND
    mine.parent.mkdir(parents=True)
    mine.write_text("MY OWN COMMAND, never installed by llmwiki\n", encoding="utf-8")

    report = run_install(dest=dest)

    assert report["pruned"] == []
    assert mine.is_file()
    assert mine.read_text(encoding="utf-8").startswith("MY OWN COMMAND")
    assert report["kept"] == [RETIRED_COMMAND]
    assert not list(dest.rglob("*.bak"))


def test_customised_retired_command_is_kept(
    tmp_path: Path, shipped_relic: bytes
) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    stale = dest / RETIRED_COMMAND
    stale.write_bytes(shipped_relic + b"\nmy own extra step\n")

    report = run_install(dest=dest)

    assert report["pruned"] == []
    assert stale.is_file()
    assert report["kept"] == [RETIRED_COMMAND]


def test_user_own_command_is_never_touched(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    mine = dest / "commands" / "my-custom.md"
    mine.write_text("mine\n", encoding="utf-8")

    report = run_install(dest=dest)

    assert report["pruned"] == []
    assert report["kept"] == []
    assert mine.read_text(encoding="utf-8") == "mine\n"
    assert not (dest / "commands" / "my-custom.md.bak").exists()


def _record(dest: Path, rel: str, payload: bytes) -> None:
    """Add ``rel`` to the manifest with the digest of ``payload``."""
    manifest = _read_manifest(dest)
    manifest["paths"] = {**manifest["paths"], rel: _digest(payload)}
    (dest / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")


def test_manifest_path_dropped_from_kit_is_pruned(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    dropped = dest / "commands" / "wiki-gone.md"
    payload = b"dropped\n"
    dropped.write_bytes(payload)
    _record(dest, "commands/wiki-gone.md", payload)

    report = run_install(dest=dest)

    assert report["pruned"] == ["commands/wiki-gone.md"]
    assert not dropped.exists()
    assert not (dest / "commands" / "wiki-gone.md.bak").exists()
    assert "commands/wiki-gone.md" not in _read_manifest(dest)["paths"]


def test_manifest_path_modified_since_install_is_not_pruned(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    dropped = dest / "commands" / "wiki-gone.md"
    dropped.write_bytes(b"as installed\n")
    _record(dest, "commands/wiki-gone.md", b"as installed\n")
    dropped.write_bytes(b"as installed\nplus my edit\n")

    report = run_install(dest=dest)

    assert report["pruned"] == []
    assert dropped.read_bytes() == b"as installed\nplus my edit\n"
    assert report["kept"] == ["commands/wiki-gone.md"]


def test_old_list_shape_manifest_prunes_nothing(tmp_path: Path) -> None:
    """A pre-digest manifest records no provenance, so it authorises no delete."""
    dest = tmp_path / "agent"
    run_install(dest=dest)
    dropped = dest / "commands" / "wiki-gone.md"
    dropped.write_bytes(b"dropped\n")
    legacy = {"version": "1.0.0", "paths": ["commands/wiki-gone.md"]}
    (dest / MANIFEST_NAME).write_text(json.dumps(legacy), encoding="utf-8")

    report = run_install(dest=dest)

    assert report["errors"] == []
    assert report["pruned"] == []
    assert report["kept"] == []
    assert dropped.is_file()


def test_dry_run_reports_prune_but_deletes_nothing(
    tmp_path: Path, shipped_relic: bytes
) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    stale = dest / RETIRED_COMMAND
    stale.write_bytes(shipped_relic)
    before = _snapshot(dest)

    report = run_install(dest=dest, dry_run=True)

    assert report["pruned"] == [RETIRED_COMMAND]
    assert stale.read_bytes() == shipped_relic
    assert not (dest / f"{RETIRED_COMMAND}.bak").exists()
    assert _snapshot(dest) == before


def test_cli_reports_pruned_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], shipped_relic: bytes
) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    (dest / RETIRED_COMMAND).write_bytes(shipped_relic)
    capsys.readouterr()
    args = build_parser().parse_args(["install-agent-kit", "--dest", str(dest)])

    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert f"pruned     {dest / RETIRED_COMMAND}" in out
    assert "pruned:     1" in out


def test_cli_reports_kept_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    mine = dest / RETIRED_COMMAND
    mine.parent.mkdir(parents=True)
    mine.write_text("mine\n", encoding="utf-8")
    capsys.readouterr()
    args = build_parser().parse_args(["install-agent-kit", "--dest", str(dest)])

    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert f"kept       {mine}" in out
    assert "left in place" in out
    assert mine.is_file()


def test_second_install_prunes_and_writes_nothing(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    before = _snapshot(dest)

    report = run_install(dest=dest)

    assert report["written"] == []
    assert report["pruned"] == []
    assert report["backed_up"] == []
    assert report["changed"] is False
    assert _snapshot(dest) == before


@pytest.mark.parametrize(
    "body",
    [
        "",
        "not json at all",
        "[]",
        '{"paths": "commands/x.md"}',
        '{"paths": [7]}',
        '{"paths": ["commands/wiki-gone.md"]}',
        '{"paths": {"commands/a\u0000b.md": "0"}}',
        '{"paths": {"commands/wiki-gone.md": 7}}',
    ],
)
def test_broken_manifest_does_not_crash_or_over_prune(
    tmp_path: Path, body: str, shipped_relic: bytes
) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    keep = dest / "commands" / "my-custom.md"
    keep.write_text("mine\n", encoding="utf-8")
    (dest / RETIRED_COMMAND).write_bytes(shipped_relic)
    (dest / MANIFEST_NAME).write_text(body, encoding="utf-8")

    report = run_install(dest=dest)

    assert report["errors"] == []
    assert report["pruned"] == [RETIRED_COMMAND]
    assert keep.is_file()


def test_missing_manifest_prunes_only_retired_paths(
    tmp_path: Path, shipped_relic: bytes
) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)
    (dest / MANIFEST_NAME).unlink()
    keep = dest / "commands" / "my-custom.md"
    keep.write_text("mine\n", encoding="utf-8")
    (dest / RETIRED_COMMAND).write_bytes(shipped_relic)

    report = run_install(dest=dest)

    assert report["errors"] == []
    assert report["pruned"] == [RETIRED_COMMAND]
    assert keep.is_file()


def test_manifest_path_traversal_entries_delete_nothing(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    outside = tmp_path / "evil.md"
    payload = b"outside the dest\n"
    outside.write_bytes(payload)
    run_install(dest=dest)
    manifest = _read_manifest(dest)
    manifest["paths"] = {
        rel: _digest(payload)
        for rel in (
            "commands/../../evil.md",
            "../evil.md",
            str(outside),
            "/etc/passwd",
            "notes/elsewhere.md",
            "..",
        )
    }
    (dest / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")

    report = run_install(dest=dest)

    assert report["pruned"] == []
    assert report["errors"] == []
    assert outside.read_bytes() == payload
    assert not list(tmp_path.glob("*.bak"))


def test_manifest_records_a_digest_per_installed_path(tmp_path: Path) -> None:
    dest = tmp_path / "agent"
    run_install(dest=dest)

    manifest = _read_manifest(dest)
    assert manifest["version"] == __version__
    paths = manifest["paths"]
    assert isinstance(paths, dict)
    assert sorted(paths) == sorted(rel for rel, _src in kit_files())
    assert f"commands/{KIT_COMMAND}" in paths
    for rel, src in kit_files():
        assert paths[rel] == _digest(src.read_bytes())
    assert MANIFEST_NAME not in {rel for rel, _src in kit_files()}
    assert not (dest / "commands" / MANIFEST_NAME).exists()


def test_manifest_records_only_what_landed(tmp_path: Path) -> None:
    """A file that could not be written is neither manifested nor prunable later."""
    dest = tmp_path / "agent"
    blocked = dest / "commands" / KIT_COMMAND
    blocked.mkdir(parents=True)

    report = run_install(dest=dest)

    assert any(err.startswith(f"{blocked}") for err in report["errors"])
    paths = _read_manifest(dest)["paths"]
    assert f"commands/{KIT_COMMAND}" not in paths
    assert f"skills/{KIT_SKILL.as_posix()}" in paths


def test_dry_run_writes_no_manifest(tmp_path: Path) -> None:
    dest = tmp_path / "agent"

    run_install(dest=dest, dry_run=True)

    assert not (dest / MANIFEST_NAME).exists()


# ─── Outdated vs customised (#286) ────────────────────────────────────

OLD_VERSION = "0.0.1-old"
OLD_REVISION = b"# /wiki-sync\n\nThe revision an older llmwiki installed here.\n"


def _make_outdated(dest: Path, rel: str, *, version: str = OLD_VERSION) -> bytes:
    """Leave the state an older install does: our own bytes, recorded as ours."""
    run_install(dest=dest)
    (dest / rel).write_bytes(OLD_REVISION)
    manifest = _read_manifest(dest)
    manifest["version"] = version
    manifest["paths"] = {**manifest["paths"], rel: _digest(OLD_REVISION)}
    (dest / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return OLD_REVISION


def test_outdated_file_is_reported_and_replaced_without_a_backup(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    _make_outdated(dest, rel)

    report = run_install(dest=dest)

    assert report["errors"] == []
    assert report["outdated"] == [rel]
    assert report["customised"] == []
    assert rel in report["written"]
    assert report["backed_up"] == []
    assert not (dest / f"{rel}.bak").exists()
    assert not list(dest.rglob("*.bak"))
    assert (dest / rel).read_bytes() == (COMMANDS_DIR / KIT_COMMAND).read_bytes()


def test_customised_file_is_reported_and_its_bytes_are_backed_up(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    run_install(dest=dest)
    mine = b"# /wiki-sync\n\nmy own step\n"
    (dest / rel).write_bytes(mine)
    capsys.readouterr()

    report = run_install(dest=dest)
    install_agent_kit.print_report(report)
    out = capsys.readouterr().out

    assert report["customised"] == [rel]
    assert report["outdated"] == []
    assert rel in report["written"]
    assert report["backed_up"] == [f"{rel}.bak"]
    assert (dest / f"{rel}.bak").read_bytes() == mine
    assert "customised" in out
    assert "your edits cannot be merged" in out
    assert f"saved to {dest / rel}.bak" in out


def test_report_prints_absolute_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    outdated_rel = f"commands/{KIT_COMMAND}"
    customised_rel = f"skills/{KIT_SKILL.as_posix()}"
    _make_outdated(dest, outdated_rel)
    (dest / customised_rel).write_bytes(b"my own step\n")
    kept = dest / RETIRED_COMMAND
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text("mine\n", encoding="utf-8")
    untouched = next(
        rel for rel, _src in kit_files() if rel not in {outdated_rel, customised_rel}
    )
    capsys.readouterr()
    args = build_parser().parse_args(["install-agent-kit", "--dest", str(dest)])

    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert f"dest:       {dest}" in out
    assert f"wrote      {dest / outdated_rel}" in out
    assert f"outdated   {dest / outdated_rel}" in out
    assert f"customised {dest / customised_rel}" in out
    assert f"kept       {kept}" in out
    assert f"unchanged  {dest / untouched}" in out


def test_outdated_report_names_the_version_that_installed_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    _make_outdated(dest, rel)
    capsys.readouterr()

    report = run_install(dest=dest)
    install_agent_kit.print_report(report)
    out = capsys.readouterr().out

    assert report["installed_version"] == OLD_VERSION
    assert report["package_version"] == __version__
    assert report["attributed_versions"] == {rel: OLD_VERSION}
    assert f"(installed by {OLD_VERSION})" in out


def test_customised_report_names_the_version_the_user_patched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    run_install(dest=dest)
    (dest / rel).write_bytes(b"my own step\n")
    capsys.readouterr()

    report = run_install(dest=dest)
    install_agent_kit.print_report(report)
    out = capsys.readouterr().out

    assert report["attributed_versions"] == {rel: __version__}
    assert f"(patched from {__version__})" in out


def test_no_manifest_attributes_no_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    (dest / "commands").mkdir(parents=True)
    (dest / rel).write_bytes(b"mine, from before any manifest\n")
    capsys.readouterr()

    report = run_install(dest=dest)
    install_agent_kit.print_report(report)
    out = capsys.readouterr().out

    assert report["installed_version"] is None
    assert report["attributed_versions"] == {}
    assert report["customised"] == [rel]
    assert "installed by" not in out
    assert "patched from" not in out


def test_second_customised_overwrite_uses_numbered_backup_not_bak_clobber(
    tmp_path: Path,
) -> None:
    """#224 — first rescue stays in .bak; second goes to .bak.1."""
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    run_install(dest=dest)
    first = b"MY CUSTOMISATION\n"
    second = b"SOMETHING ELSE\n"
    (dest / rel).write_bytes(first)

    r1 = run_install(dest=dest)
    assert r1["errors"] == []
    assert r1["customised"] == [rel]
    assert r1["backed_up"] == [f"{rel}.bak"]
    primary = dest / f"{rel}.bak"
    assert primary.is_file()
    assert primary.read_bytes() == first

    (dest / rel).write_bytes(second)
    r2 = run_install(dest=dest)
    assert r2["errors"] == []
    assert r2["customised"] == [rel]
    assert f"{rel}.bak.1" in r2["backed_up"]
    assert primary.read_bytes() == first
    assert (dest / f"{rel}.bak.1").read_bytes() == second
    assert (dest / rel).read_bytes() == (COMMANDS_DIR / KIT_COMMAND).read_bytes()


def test_identical_customised_reinstall_does_not_dup_backup(
    tmp_path: Path,
) -> None:
    """#224 — re-run install with same customised bytes as .bak: no new file."""
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    run_install(dest=dest)
    custom = b"# /wiki-sync\n\nmy own step\n"
    (dest / rel).write_bytes(custom)

    r1 = run_install(dest=dest)
    assert r1["backed_up"] == [f"{rel}.bak"]

    r2 = run_install(dest=dest)
    assert r2["errors"] == []
    assert r2["backed_up"] == []
    assert r2["changed"] is False
    assert rel in r2["unchanged"]
    assert not (dest / f"{rel}.bak.1").exists()
    assert (dest / f"{rel}.bak").read_bytes() == custom


def test_dry_run_classifies_outdated_and_customised_and_writes_nothing(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "agent"
    outdated_rel = f"commands/{KIT_COMMAND}"
    customised_rel = f"skills/{KIT_SKILL.as_posix()}"
    stale = _make_outdated(dest, outdated_rel)
    mine = b"my own skill\n"
    (dest / customised_rel).write_bytes(mine)
    before = _snapshot(dest)

    report = run_install(dest=dest, dry_run=True)

    assert report["outdated"] == [outdated_rel]
    assert report["customised"] == [customised_rel]
    assert report["backed_up"] == [f"{customised_rel}.bak"]
    # Both attributions read OLD_VERSION because _make_outdated stamps that
    # version over a manifest the current kit wrote, which is a pairing
    # _write_manifest never produces on its own.
    assert report["attributed_versions"] == {
        outdated_rel: OLD_VERSION,
        customised_rel: OLD_VERSION,
    }
    assert (dest / outdated_rel).read_bytes() == stale
    assert (dest / customised_rel).read_bytes() == mine
    assert _snapshot(dest) == before


def test_a_backup_that_could_not_be_written_is_never_claimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed ``.bak`` reports the error alone, never a rescue that did not happen."""
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    run_install(dest=dest)
    mine = b"# /wiki-sync\n\nmy own step\n"
    (dest / rel).write_bytes(mine)
    write_bytes = Path.write_bytes

    def refuse_backups(self: Path, data: bytes) -> int:
        if ".bak" in self.name:
            raise OSError(13, "Permission denied")
        return write_bytes(self, data)

    monkeypatch.setattr(Path, "write_bytes", refuse_backups)
    capsys.readouterr()

    report = run_install(dest=dest)
    install_agent_kit.print_report(report)
    out = capsys.readouterr().out

    assert report["customised"] == []
    assert report["backed_up"] == []
    assert rel not in report["written"]
    assert report["errors"] == [
        f"{dest / rel}.bak: [Errno 13] Permission denied"
    ]
    assert not (dest / f"{rel}.bak").exists()
    assert (dest / rel).read_bytes() == mine
    assert "saved to" not in out


def test_a_retired_digest_never_replaces_a_shipped_file_unbacked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the manifest says what llmwiki put at a path the kit still ships.

    A name that was retired and later resurrected fails safe: bytes matching
    the retired revision are somebody's edit until the manifest says otherwise,
    so they are backed up rather than replaced silently.
    """
    dest = tmp_path / "agent"
    rel = f"commands/{KIT_COMMAND}"
    resurrected = b"# /wiki-sync\n\nA revision retired under this name.\n"
    run_install(dest=dest)
    (dest / rel).write_bytes(resurrected)
    monkeypatch.setattr(
        install_agent_kit,
        "RETIRED_PATHS",
        {rel: frozenset({_digest(resurrected)})},
    )

    report = run_install(dest=dest)

    assert report["outdated"] == []
    assert report["customised"] == [rel]
    assert (dest / f"{rel}.bak").read_bytes() == resurrected


# ─── Commands installed as skills (#475) ──────────────────────────────

COMMAND_SKILL = "skills/wiki-sync/SKILL.md"


def _cli_install(dest: Path, *flags: str) -> int:
    args = build_parser().parse_args(["install-agent-kit", "--dest", str(dest), *flags])
    return args.func(args)


def _use_commands(monkeypatch: pytest.MonkeyPatch, root: Path, files: dict[str, str]) -> None:
    root.mkdir()
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(install_agent_kit, "COMMANDS_DIR", root)


def test_commands_as_skills_installs_every_command_as_a_skill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each command becomes a named, described skill with its text intact, beside the kit's own skills."""
    dest = tmp_path / "agent"

    assert _cli_install(dest, "--commands-as-skills") == 0

    assert "commands as skills" in capsys.readouterr().out
    assert not (dest / "commands").exists()
    assert (dest / "skills" / KIT_SKILL).read_bytes() == (SKILLS_DIR / KIT_SKILL).read_bytes()
    commands = sorted(COMMANDS_DIR.glob("*.md"))
    assert commands
    for src in commands:
        installed = (dest / "skills" / src.stem / "SKILL.md").read_bytes()
        assert installed.endswith(b"\n---\n\n" + src.read_bytes())
        meta, _body = parse_frontmatter(installed.decode("utf-8"))
        assert meta["name"] == src.stem
        assert 0 < len(meta["description"]) <= 1024


def test_command_skill_description_is_quoted_plain_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The description is the first non-empty line without Markdown marks, quoted so YAML cannot misread it."""
    _use_commands(
        monkeypatch,
        tmp_path / "kit",
        {"wiki-odd.md": '\n# Say "hi": use `C:\\new` — **now** #1\n\nBody\n'},
    )
    dest = tmp_path / "agent"

    run_install(dest=dest, commands_as_skills=True)

    lines = (dest / "skills" / "wiki-odd" / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert lines[:4] == [
        "---",
        "name: wiki-odd",
        r'description: "Say \"hi\": use C:\\new — now #1"',
        "---",
    ]


def test_skills_layout_is_remembered_until_switched_back(tmp_path: Path) -> None:
    """A plain re-run changes nothing; ``--no-commands-as-skills`` restores exactly the default install."""
    dest = tmp_path / "agent"
    plain = tmp_path / "plain"
    assert _cli_install(plain) == 0
    assert set(_read_manifest(plain)) == {"version", "paths"}
    assert _cli_install(dest, "--commands-as-skills") == 0
    as_skills = _snapshot(dest)

    assert _cli_install(dest) == 0
    assert _snapshot(dest) == as_skills

    assert _cli_install(dest, "--no-commands-as-skills") == 0
    assert _snapshot(dest) == _snapshot(plain)
    assert _cli_install(dest) == 0
    assert _snapshot(dest) == _snapshot(plain)


def test_switching_to_skills_prunes_our_commands_and_keeps_edited_ones(
    tmp_path: Path,
) -> None:
    """Switching removes unmodified command files, keeps an edited one, and a dry run only reports it."""
    dest = tmp_path / "agent"
    run_install(dest=dest)
    edited = dest / "commands" / KIT_COMMAND
    edited.write_bytes(b"my own step\n")
    before = _snapshot(dest)

    preview = run_install(dest=dest, dry_run=True, commands_as_skills=True)
    assert _snapshot(dest) == before
    report = run_install(dest=dest, commands_as_skills=True)

    others = {f"commands/{p.name}" for p in COMMANDS_DIR.glob("*.md")} - {f"commands/{KIT_COMMAND}"}
    for result in (preview, report):
        assert result["errors"] == []
        assert set(result["pruned"]) == others
        assert result["kept"] == [f"commands/{KIT_COMMAND}"]
        assert COMMAND_SKILL in result["written"]
    assert [p.name for p in (dest / "commands").iterdir()] == [KIT_COMMAND]
    assert edited.read_bytes() == b"my own step\n"


def test_command_skills_are_classified_by_their_rendered_bytes(tmp_path: Path) -> None:
    """A stale rendered skill is replaced without a backup; an edited one is backed up first."""
    dest = tmp_path / "agent"
    run_install(dest=dest, commands_as_skills=True)
    fresh = (dest / COMMAND_SKILL).read_bytes()
    assert _read_manifest(dest)["paths"][COMMAND_SKILL] == _digest(fresh)
    (dest / COMMAND_SKILL).write_bytes(OLD_REVISION)
    _record(dest, COMMAND_SKILL, OLD_REVISION)
    edited = "skills/wiki-query/SKILL.md"
    (dest / edited).write_bytes(b"mine\n")

    report = run_install(dest=dest)

    assert report["outdated"] == [COMMAND_SKILL]
    assert report["customised"] == [edited]
    assert report["backed_up"] == [f"{edited}.bak"]
    assert (dest / COMMAND_SKILL).read_bytes() == fresh


def test_command_named_like_a_skill_installs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A command that would land on a packaged skill fails the install instead of overwriting it."""
    _use_commands(monkeypatch, tmp_path / "kit", {"llmwiki-sync.md": "Clash.\n"})
    dest = tmp_path / "agent"

    assert _cli_install(dest, "--commands-as-skills") == 1

    assert f"same name: skills/{KIT_SKILL.as_posix()}" in capsys.readouterr().out
    assert not dest.exists()
