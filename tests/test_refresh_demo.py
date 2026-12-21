"""Change selection and dry-run driver for ``scripts/refresh_demo.py`` (#109)."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load():
    script = REPO / "scripts" / "refresh_demo.py"
    spec = importlib.util.spec_from_file_location("refresh_demo", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


refresh = _load()


def test_added_file_plans_add() -> None:
    plan = refresh.plan_from_git("A\tdocs/guide.md\n", "")
    assert plan == [("add", "docs/guide.md", "guide")]


def test_modified_file_is_remove_then_add() -> None:
    plan = refresh.plan_from_git("M\tdocs/guide.md\n", "")
    assert plan == [
        ("remove", "docs/guide.md", "guide"),
        ("add", "docs/guide.md", "guide"),
    ]
    assert [action for action, _path, _slug in plan] == ["remove", "add"]


def test_deleted_file_plans_remove() -> None:
    plan = refresh.plan_from_git("D\tdocs/guide.md\n", "")
    assert plan == [("remove", "docs/guide.md", "guide")]


def test_renamed_file_is_remove_old_then_add_new() -> None:
    plan = refresh.plan_from_git("R100\tdocs/old.md\tdocs/new.md\n", "")
    assert plan == [
        ("remove", "docs/old.md", "old"),
        ("add", "docs/new.md", "new"),
    ]


def test_unchanged_and_empty_inputs_produce_empty_plan() -> None:
    assert refresh.plan_from_git("", "") == []
    assert refresh.plan_from_git("M\tllmwiki/cli.py\n", "") == []


def test_uncommitted_edit_plans_remove_then_add() -> None:
    plan = refresh.plan_from_git("", " M docs/guide.md\n")
    assert plan == [
        ("remove", "docs/guide.md", "guide"),
        ("add", "docs/guide.md", "guide"),
    ]


def test_committed_then_further_edited_is_one_remove_then_add() -> None:
    plan = refresh.plan_from_git("M\tdocs/guide.md\n", " M docs/guide.md\n")
    assert plan == [
        ("remove", "docs/guide.md", "guide"),
        ("add", "docs/guide.md", "guide"),
    ]


def test_no_change_run_produces_empty_plan() -> None:
    assert refresh.plan_from_git("", "") == []


def test_maintainer_docs_and_non_markdown_are_excluded() -> None:
    diff = (
        "M\tdocs/maintainers/README.md\n"
        "A\tdocs/maintainers/surfaces/home.md\n"
        "M\tdocs/demo.gif\n"
        "A\tdocs/getting-started.md\n"
    )
    plan = refresh.plan_from_git(diff, "")
    assert plan == [("add", "docs/getting-started.md", "getting-started")]


def test_nested_path_slug_is_unique() -> None:
    plan = refresh.plan_from_git(
        "A\tdocs/i18n/zh-CN/getting-started.md\nA\tdocs/getting-started.md\n",
        "",
    )
    slugs = {slug for _action, _path, slug in plan}
    assert slugs == {"i18n-zh-cn-getting-started", "getting-started"}


def test_untracked_product_doc_is_add() -> None:
    plan = refresh.plan_from_git("", "?? docs/tutorials/new.md\n")
    assert plan == [("add", "docs/tutorials/new.md", "tutorials-new")]


def test_porcelain_rename() -> None:
    plan = refresh.plan_from_git("", "R  docs/old.md -> docs/new.md\n")
    assert plan == [
        ("remove", "docs/old.md", "old"),
        ("add", "docs/new.md", "new"),
    ]


def test_added_then_deleted_in_working_tree_drops_out() -> None:
    plan = refresh.plan_from_git("A\tdocs/ephemeral.md\n", " D docs/ephemeral.md\n")
    assert plan == []


def _raw_doc(docs: Path, rel: str, source: str) -> None:
    path = docs / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'---\ntitle: "Doc"\nsource: "{source}"\n---\n\n# Doc\n', encoding="utf-8")


def test_remove_also_takes_other_dirs_holding_the_same_source(tmp_path: Path) -> None:
    """A seed copy under a title-derived dir goes with the path-derived one (#298)."""
    docs = tmp_path / "raw" / "docs"
    _raw_doc(docs, "adapters-claude-code/claude-code-adapter.md", "docs/adapters/claude-code.md")
    _raw_doc(docs, "claude-code-adapter/claude-code-adapter.md", "docs/adapters/claude-code.md")
    _raw_doc(docs, "guide/guide.md", "docs/guide.md")
    plan = refresh.plan_from_git("M\tdocs/adapters/claude-code.md\n", "")

    assert refresh.expand_removes(plan, docs) == [
        ("remove", "docs/adapters/claude-code.md", "adapters-claude-code"),
        ("remove", "docs/adapters/claude-code.md", "claude-code-adapter"),
        ("add", "docs/adapters/claude-code.md", "adapters-claude-code"),
    ]


def test_remove_of_a_seed_only_doc_takes_its_seed_dir(tmp_path: Path) -> None:
    """A doc never refreshed before lives only under its seed dir; without
    the source lookup the remove matched nothing and the add duplicated it."""
    docs = tmp_path / "raw" / "docs"
    _raw_doc(docs, "docs-style-guide/docs-style-guide.md", "docs/style-guide.md")
    plan = refresh.plan_from_git("M\tdocs/style-guide.md\n", "")

    assert refresh.expand_removes(plan, docs) == [
        ("remove", "docs/style-guide.md", "style-guide"),
        ("remove", "docs/style-guide.md", "docs-style-guide"),
        ("add", "docs/style-guide.md", "style-guide"),
    ]


def test_add_only_plan_is_not_expanded(tmp_path: Path) -> None:
    docs = tmp_path / "raw" / "docs"
    _raw_doc(docs, "docs-style-guide/docs-style-guide.md", "docs/style-guide.md")
    plan = refresh.plan_from_git("A\tdocs/style-guide.md\n", "")

    assert refresh.expand_removes(plan, docs) == plan


def test_committed_demo_holds_each_product_doc_once() -> None:
    """Two raw-doc dirs for one ``source:`` ship the doc twice: two source
    pages with one title, competing in search and harvest (#298)."""
    by_source = refresh.doc_dirs_by_source(REPO / "demo" / "raw" / "docs")
    shared = {src: sorted(dirs) for src, dirs in by_source.items() if len(dirs) > 1}
    assert shared == {}


_HOME_DIR = re.compile(r"(?:/home/|/Users/)([A-Za-z0-9._-]+)")
_PLACEHOLDER_USERS = {"USER", "user", "you"}


def test_committed_demo_carries_no_real_home_directory() -> None:
    """demo/ is published: every home path in it must be a placeholder.

    The refresh once passed ``llmwiki add`` absolute paths, and ``add``
    records them in the vault's queue, so ``llmwiki-state.json`` shipped the
    maintainer's home directory.
    """
    listed = _git(REPO, ["ls-files", "-co", "--exclude-standard", "--", "demo"]).stdout
    found: dict[str, set[str]] = {}
    for rel in listed.splitlines():
        path = REPO / rel
        if not path.is_file() or path.suffix not in {".md", ".json", ".js", ".jsonl", ".txt"}:
            continue
        for user in _HOME_DIR.findall(path.read_text(encoding="utf-8", errors="replace")):
            if user not in _PLACEHOLDER_USERS:
                found.setdefault(rel, set()).add(user)
    assert found == {}


def test_synth_argv_scopes_to_added_raw_docs(tmp_path: Path) -> None:
    vault = tmp_path / "demo"
    (vault / "raw" / "docs" / "guide").mkdir(parents=True)
    (vault / "raw" / "docs" / "guide" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (vault / "raw" / "docs" / "other").mkdir(parents=True)
    (vault / "raw" / "docs" / "other" / "other.md").write_text("# Other\n", encoding="utf-8")
    plan = [
        ("remove", "docs/guide.md", "guide"),
        ("add", "docs/guide.md", "guide"),
    ]
    argv = refresh.synth_argv_for_added_docs(vault, plan)
    assert argv is not None
    assert argv[:4] == ["synth", "--vault", str(vault), "--docs-only"]
    assert argv.count("--path") == 1
    assert "raw/docs/guide/guide.md" in argv
    assert "raw/docs/other/other.md" not in argv


def test_synth_argv_none_when_plan_is_remove_only(tmp_path: Path) -> None:
    vault = tmp_path / "demo"
    (vault / "raw" / "docs" / "keep").mkdir(parents=True)
    (vault / "raw" / "docs" / "keep" / "keep.md").write_text("# Keep\n", encoding="utf-8")
    plan = [("remove", "docs/keep.md", "keep")]
    assert refresh.synth_argv_for_added_docs(vault, plan) is None


def test_synth_argv_none_when_added_slug_has_no_raw_yet(tmp_path: Path) -> None:
    vault = tmp_path / "demo"
    vault.mkdir()
    plan = [("add", "docs/guide.md", "guide")]
    assert refresh.synth_argv_for_added_docs(vault, plan) is None


def test_missing_wiki_for_doc_slugs_reports_uncovered_raw(tmp_path: Path) -> None:
    vault = tmp_path / "demo"
    raw_dir = vault / "raw" / "docs" / "guide"
    raw_dir.mkdir(parents=True)
    (raw_dir / "guide.md").write_text("# Guide\n", encoding="utf-8")
    gaps = refresh.missing_wiki_for_doc_slugs(vault, ["guide"])
    assert gaps == ["raw/docs/guide/guide.md"]


def test_missing_wiki_for_doc_slugs_accepts_dated_wiki_stem(tmp_path: Path) -> None:
    vault = tmp_path / "demo"
    raw_dir = vault / "raw" / "docs" / "guide"
    wiki_dir = vault / "wiki" / "sources" / "guide"
    raw_dir.mkdir(parents=True)
    wiki_dir.mkdir(parents=True)
    (raw_dir / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (wiki_dir / "2026-09-07-guide.md").write_text("# Guide\n", encoding="utf-8")
    assert refresh.missing_wiki_for_doc_slugs(vault, ["guide"]) == []


def test_run_refresh_fails_when_synth_leaves_wiki_gaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Incomplete synth must not advance the pin (lint alone is not enough)."""
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nedited\n", encoding="utf-8")
    _git(repo, ["add", "docs/guide.md"])
    _git(repo, ["commit", "-m", "edit guide"])
    pin_before = (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8")

    def fake_run(_exe: str, _repo: Path, argv: list[str]):
        if argv and argv[0] == "add":
            slug = argv[argv.index("--project") + 1]
            dest = repo / "demo" / "raw" / "docs" / slug
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "guide.md").write_text("# Guide\n", encoding="utf-8")
        # synth succeeds but writes no wiki pages — the coverage gate must catch it
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(refresh, "_run_llmwiki", fake_run)
    assert refresh.run_refresh(repo, dry_run=False) == 1
    assert (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8") == pin_before


def _interrupted_refresh(tmp_path: Path) -> tuple[Path, str]:
    """A refresh whose removes and adds ran but whose synth never wrote pages."""
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nedited\n", encoding="utf-8")
    _git(repo, ["add", "docs/guide.md"])
    _git(repo, ["commit", "-m", "edit guide"])
    pin_before = (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8")
    raw = repo / "demo" / "raw" / "docs" / "guide"
    raw.mkdir(parents=True)
    (raw / "guide-01.md").write_text("# Guide 1\n", encoding="utf-8")
    (raw / "guide-02.md").write_text("# Guide 2\n", encoding="utf-8")
    pages = repo / "demo" / "wiki" / "sources" / "guide"
    pages.mkdir(parents=True)
    (pages / "2026-09-28-guide-01.md").write_text(
        "---\nsource_file: raw/docs/guide/guide-01.md\n---\n", encoding="utf-8",
    )
    # Marker written when remove/add started; --resume requires it.
    (repo / refresh.REFRESH_PENDING_REL).write_text("1\n", encoding="utf-8")
    return repo, pin_before


def test_resume_synthesizes_only_the_missing_docs_in_one_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rerun would remove and re-add every doc again; --resume finishes the
    synth for the gaps alone, then advances the pin."""
    repo, pin_before = _interrupted_refresh(tmp_path)
    calls: list[list[str]] = []

    def fake_run(_exe: str, _repo: Path, argv: list[str]):
        calls.append(list(argv))
        if argv[:1] == ["synth"] and "--check" not in argv:
            (repo / "demo" / "wiki" / "sources" / "guide" / "2026-09-28-guide-02.md").write_text(
                "---\nsource_file: raw/docs/guide/guide-02.md\n---\n", encoding="utf-8",
            )
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(refresh, "_run_llmwiki", fake_run)
    assert refresh.run_refresh(repo, resume=True) == 0

    assert not [c for c in calls if c[:1] in (["remove"], ["add"])]
    synth = [c for c in calls if c[:1] == ["synth"] and "--check" not in c]
    assert len(synth) == 1
    assert [synth[0][i + 1] for i, a in enumerate(synth[0]) if a == "--path"] == [
        "raw/docs/guide/guide-02.md",
    ]
    assert (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8") != pin_before
    assert not (repo / refresh.REFRESH_PENDING_REL).exists()


def test_resume_refuses_a_refresh_that_never_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the pending marker, resume must not advance the pin — even when
    dirt under raw/docs and old wiki pages would make porcelain look active."""
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nedited\n", encoding="utf-8")
    _git(repo, ["add", "docs/guide.md"])
    _git(repo, ["commit", "-m", "edit guide"])
    pin_before = (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8")
    # Unrelated dirt + a covering page would fool a porcelain-based guard.
    dirt = repo / "demo" / "raw" / "docs" / "guide"
    dirt.mkdir(parents=True)
    (dirt / "guide.md").write_text("# old\n", encoding="utf-8")
    pages = repo / "demo" / "wiki" / "sources" / "guide"
    pages.mkdir(parents=True)
    (pages / "guide.md").write_text(
        "---\nsource_file: raw/docs/guide/guide.md\n---\n", encoding="utf-8",
    )
    run = MagicMock()
    monkeypatch.setattr(refresh, "_run_llmwiki", run)

    assert refresh.run_refresh(repo, resume=True) == 1

    run.assert_not_called()
    assert (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8") == pin_before


def test_resume_works_after_raw_checkpoint_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mid-cut commit of raw/docs leaves clean porcelain; the marker still
    proves the refresh started, so --resume must finish synth and advance."""
    repo, pin_before = _interrupted_refresh(tmp_path)
    _git(repo, ["add", "demo/raw/docs/guide"])
    _git(repo, ["commit", "-m", "checkpoint raw docs"])
    # Porcelain under the slug is clean; marker remains.
    assert not _git(repo, ["status", "--porcelain", "--", "demo/raw/docs/guide"]).stdout.strip()
    assert (repo / refresh.REFRESH_PENDING_REL).is_file()

    def fake_run(_exe: str, _repo: Path, argv: list[str]):
        if argv[:1] == ["synth"] and "--check" not in argv:
            (repo / "demo" / "wiki" / "sources" / "guide" / "2026-09-28-guide-02.md").write_text(
                "---\nsource_file: raw/docs/guide/guide-02.md\n---\n", encoding="utf-8",
            )
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(refresh, "_run_llmwiki", fake_run)
    assert refresh.run_refresh(repo, resume=True) == 0
    assert (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8") != pin_before
    assert not (repo / refresh.REFRESH_PENDING_REL).exists()


def test_run_refresh_passes_path_scoped_synth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real refresh must not call vault-wide ``synth --docs-only`` without ``--path``."""
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nedited\n", encoding="utf-8")
    _git(repo, ["add", "docs/guide.md"])
    _git(repo, ["commit", "-m", "edit guide"])

    calls: list[list[str]] = []

    def fake_run_seeded(_exe: str, _repo: Path, argv: list[str]):
        calls.append(list(argv))
        if argv and argv[0] == "add":
            # `--project <slug>` is the last flag pair in refresh_demo's add argv.
            slug = argv[argv.index("--project") + 1]
            dest = repo / "demo" / "raw" / "docs" / slug
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "guide.md").write_text("# Guide\n", encoding="utf-8")
        if argv and argv[0] == "synth" and "--check" not in argv:
            # Coverage gate after synth needs a wiki page per added raw doc.
            slug = "guide"
            raw = repo / "demo" / "raw" / "docs" / slug / "guide.md"
            wiki_dir = repo / "demo" / "wiki" / "sources" / slug
            wiki_dir.mkdir(parents=True, exist_ok=True)
            rel = raw.relative_to(repo / "demo").as_posix()
            (wiki_dir / "2026-09-07-guide.md").write_text(
                f"---\nsource_file: {rel}\n---\n# Guide\n",
                encoding="utf-8",
            )
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(refresh, "_run_llmwiki", fake_run_seeded)
    rc = refresh.run_refresh(repo, dry_run=False)
    assert rc == 0
    synth_calls = [c for c in calls if c[:1] == ["synth"] and "--check" not in c]
    assert len(synth_calls) == 1
    synth = synth_calls[0]
    assert "--docs-only" in synth
    assert "--path" in synth
    assert "raw/docs/guide/guide.md" in synth
    # Must not be the old vault-wide form: synth --vault … --docs-only with no --path.
    assert synth != ["synth", "--vault", str(repo / "demo"), "--docs-only"]
    # `add` records the path it is given in the published demo state, so it
    # must be the repo-relative doc path, never an absolute one.
    add_calls = [c for c in calls if c[:1] == ["add"]]
    assert [c[1] for c in add_calls] == ["docs/guide.md"]


# ── git fixture / --dry-run ───────────────────────────────────────────────


def _git(repo: Path, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=check,
    )


def _seed_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, ["init", "-b", "main"])
    _git(repo, ["config", "user.name", "Test"])
    _git(repo, ["config", "user.email", "test@example.com"])
    _git(repo, ["config", "commit.gpgsign", "false"])
    (repo / "docs" / "maintainers").mkdir(parents=True)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nbody\n", encoding="utf-8")
    (repo / "docs" / "keep.md").write_text("# Keep\n\nbody\n", encoding="utf-8")
    (repo / "docs" / "maintainers" / "note.md").write_text("# Maintainer\n", encoding="utf-8")
    (repo / "demo").mkdir()
    _git(repo, ["add", "docs"])
    _git(repo, ["commit", "-m", "seed"])
    sha = _git(repo, ["rev-parse", "HEAD"]).stdout.strip()
    (repo / "demo" / ".demo-source-rev").write_text(sha + "\n", encoding="utf-8")
    return repo


def _snapshot(repo: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for path in repo.rglob("*"):
        if path.is_file() and ".git" not in path.parts:
            files[path.relative_to(repo).as_posix()] = path.read_text(encoding="utf-8")
    return files


def test_dry_run_no_change_prints_empty_plan_and_writes_nothing(tmp_path: Path) -> None:
    repo = _seed_repo(tmp_path)
    before = _snapshot(repo)
    rc = refresh.run_refresh(repo, dry_run=True)
    assert rc == 0
    assert _snapshot(repo) == before


def test_dry_run_added_prints_add(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "new.md").write_text("# New\n", encoding="utf-8")
    _git(repo, ["add", "docs/new.md"])
    _git(repo, ["commit", "-m", "add new"])
    before = _snapshot(repo)
    rc = refresh.run_refresh(repo, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "docs/new.md" in out
    assert "add" in out
    assert "remove" not in out
    assert _snapshot(repo) == before


def test_dry_run_modified_prints_remove_then_add(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nedited\n", encoding="utf-8")
    _git(repo, ["add", "docs/guide.md"])
    _git(repo, ["commit", "-m", "edit guide"])
    before = _snapshot(repo)
    rc = refresh.run_refresh(repo, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    remove_at = out.index("remove")
    add_at = out.index("add")
    assert remove_at < add_at
    assert "docs/guide.md" in out
    assert _snapshot(repo) == before


def test_dry_run_deleted_prints_remove(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _seed_repo(tmp_path)
    _git(repo, ["rm", "docs/keep.md"])
    _git(repo, ["commit", "-m", "drop keep"])
    before = _snapshot(repo)
    rc = refresh.run_refresh(repo, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "remove" in out and "docs/keep.md" in out
    assert "add" not in out
    assert _snapshot(repo) == before


def test_dry_run_renamed_prints_remove_old_add_new(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _seed_repo(tmp_path)
    _git(repo, ["mv", "docs/guide.md", "docs/renamed.md"])
    _git(repo, ["commit", "-m", "rename guide"])
    before = _snapshot(repo)
    rc = refresh.run_refresh(repo, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "docs/guide.md" in out
    assert "docs/renamed.md" in out
    assert out.index("remove") < out.index("add")
    assert _snapshot(repo) == before


def test_dry_run_uncommitted_edit_is_picked_up(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "guide.md").write_text("# Guide\n\nworking tree\n", encoding="utf-8")
    before = _snapshot(repo)
    rc = refresh.run_refresh(repo, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "docs/guide.md" in out
    assert "remove" in out and "add" in out
    assert _snapshot(repo) == before


def test_dry_run_ignores_maintainer_docs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _seed_repo(tmp_path)
    (repo / "docs" / "maintainers" / "note.md").write_text("# Changed\n", encoding="utf-8")
    _git(repo, ["add", "docs/maintainers/note.md"])
    _git(repo, ["commit", "-m", "maintainer only"])
    rc = refresh.run_refresh(repo, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "docs/maintainers" not in out
    assert "no changes" in out or "0 action" in out or "(no changes)" in out


def test_dry_run_does_not_write_source_rev(tmp_path: Path) -> None:
    repo = _seed_repo(tmp_path)
    recorded = (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8")
    (repo / "docs" / "guide.md").write_text("# Guide\n\nedited\n", encoding="utf-8")
    refresh.run_refresh(repo, dry_run=True)
    assert (repo / "demo" / ".demo-source-rev").read_text(encoding="utf-8") == recorded


def test_main_dry_run_from_fixture_cwd(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _seed_repo(tmp_path)
    rc = refresh.main(["--dry-run"], cwd=repo)
    out = capsys.readouterr().out
    assert rc == 0
    assert "dry-run" in out
    assert "(no changes)" in out or "0 action" in out or "no changes" in out


def test_script_runs_as_plain_python3_invocation(tmp_path: Path) -> None:
    """`python3 scripts/refresh_demo.py` imports llmwiki without PYTHONPATH.

    ``-I`` drops PYTHONPATH and the working directory from ``sys.path``. Only
    the minimal CI leg (no editable install) catches a regression here.
    """
    result = subprocess.run(
        [sys.executable, "-I", str(REPO / "scripts" / "refresh_demo.py"), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "--verify-slugs" in result.stdout
