"""Acceptance tests for Download .md on document, topic and project pages (#433).

One synthetic vault is built twice by ``build_site``: into ``<vault>/site`` and
into a folder outside the vault.

# @layer: integration
# @spec: 433-download-md-all-pages
# @regression
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import pytest

import llmwiki.build as build_mod
from llmwiki.config_schedule import bind_vault, clear_vault_binding
from llmwiki.topics import topic_slug
from tests.settings_sandbox import install_sandbox

_NON_LATIN = "Заметки-о-сборке"
_SPACED = "Пакетная обработка"
_VAULT_ROW = re.compile(r"<div [^>]*data-vault-file[^>]*>(.*?)</div>", re.S)
_ANCHOR = re.compile(r'<a [^>]*href="([^"]+)"[^>]*>([^<]+)</a>')


@dataclass(frozen=True)
class _Built:
    vault: Path
    site: Path
    outside: Path


def _write(path: Path, frontmatter: dict[str, str], body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = "".join(f"{key}: {value}\n" for key, value in frontmatter.items())
    path.write_text(f"---\n{head}---\n\n{body}\n", encoding="utf-8")


def _make_vault(vault: Path) -> None:
    """Documents, two curated topics, one described and one undescribed project."""
    links = "\n".join(f"- [[{t}]]" for t in ("Hazel", _SPACED, "Sparse", "Unfiled", "demo", "seeded"))
    for project in ("demo", "orphan", "seeded"):
        for day in (1, 9):
            stem = f"{project}-s{day}"
            date = f"2026-04-0{day}"
            rel = f"raw/sessions/{project}/{stem}.md"
            meta = {
                "title": stem, "type": "source", "project": project, "slug": stem,
                "date": date, "started": f"{date}T09-00", "source_file": rel,
            }
            _write(vault / rel, meta, f"# {stem}")
            _write(vault / "wiki" / "sources" / project / f"{stem}.md", meta,
                   f"## Connections\n\n{links}")
    for folder, kind, name in (
        ("entities", "entity", "Hazel"),
        ("concepts", "concept", _SPACED),
        ("projects", "project", "demo"),
    ):
        _write(vault / "wiki" / folder / f"{name}.md",
               {"title": name, "type": kind}, f"# {name}\n\nA fixture page.")
    # The page `sync` seeds for a project nobody has described yet.
    sessions = build_mod.group_by_project(
        build_mod.discover_sources(vault / "raw" / "sessions")
    )
    for _path, meta, _body in sessions["seeded"]:
        meta["summary"] = "Fix the parser --- and its tests"
    build_mod.ensure_project_stubs(
        {"seeded": sessions["seeded"]}, vault / "wiki" / "projects"
    )
    docs = vault / "raw" / "docs"
    for name in ("notes", _NON_LATIN):
        _write(docs / f"{name}.md", {"title": name, "type": "source"}, f"# {name}")
    for part in (1, 2, 3):
        _write(docs / "guide" / f"guide-0{part}.md",
               {"title": f'"Guide (part {part}/3: S)"', "type": "source"}, "Text.")


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Built]:
    root = tmp_path_factory.mktemp("vault-links")
    result = _Built(root / "vault", root / "vault" / "site", root / "public")
    _make_vault(result.vault)
    with pytest.MonkeyPatch.context() as mp:
        # Module fixtures run before the per-test sandbox, so install one here.
        install_sandbox(root, mp)
        mp.setattr("llmwiki.config_schedule.load_default_vault_path", lambda: result.vault)
        mp.setattr(build_mod, "compile_docs_site", lambda *a, **k: [])
        bind_vault(result.vault)
        try:
            for out in (result.site, result.outside):
                assert build_mod.build_site(
                    out_dir=out,
                    raw_sessions=result.vault / "raw" / "sessions",
                    raw_dir=result.vault / "raw",
                    wiki_dir=result.vault / "wiki",
                ) == 0
        finally:
            clear_vault_binding()
    yield result


def _vault_links(site: Path) -> dict[str, list[tuple[str, Path]]]:
    """Every vault button on the site: page -> (label, file the address opens)."""
    found: dict[str, list[tuple[str, Path]]] = {}
    for page in site.rglob("*.html"):
        for row in _VAULT_ROW.findall(page.read_text(encoding="utf-8")):
            found.setdefault(page.relative_to(site).as_posix(), []).extend(
                (label, Path(os.path.normpath(page.parent / unquote(href))))
                for href, label in _ANCHOR.findall(row)
            )
    return found


def test_every_described_page_links_to_its_original_in_the_vault(built: _Built):
    """Document, topic and project pages, and no others, open their vault originals."""
    docs = built.vault / "raw" / "docs"
    wiki = built.vault / "wiki"

    def one(path: Path) -> list[tuple[str, Path]]:
        return [("Download .md", path)]

    expected = {
        "documents/notes.html": one(docs / "notes.md"),
        f"documents/{_NON_LATIN}.html": one(docs / f"{_NON_LATIN}.md"),
        "documents/guide/guide.html": [
            (f"Download part {i} .md", docs / "guide" / f"guide-0{i}.md") for i in (1, 2, 3)
        ],
        "topics/hazel.html": one(wiki / "entities" / "Hazel.md"),
        f"topics/{topic_slug(_SPACED)}.html": one(wiki / "concepts" / f"{_SPACED}.md"),
        "topics/demo.html": one(wiki / "projects" / "demo.md"),
        "projects/demo.html": one(wiki / "projects" / "demo.md"),
    }
    links = _vault_links(built.site)
    assert links == expected
    assert all(target.is_file() for row in links.values() for _, target in row)


@pytest.mark.parametrize(
    "page", ["topics/sparse.html", "topics/unfiled.html", "projects/orphan.html"]
)
def test_page_no_wiki_page_describes_has_no_button(built: _Built, page: str):
    """A topic or project without a wiki page is published with no vault button."""
    assert "data-vault-file" not in (built.site / page).read_text(encoding="utf-8")


@pytest.mark.parametrize("page", ["projects/seeded.html", "topics/seeded.html"])
def test_untouched_project_stub_has_no_button(built: _Built, page: str):
    """A project page holding only the auto-generated note is not worth a button."""
    assert (built.vault / "wiki" / "projects" / "seeded.md").is_file()
    assert "data-vault-file" not in (built.site / page).read_text(encoding="utf-8")


def test_build_adds_no_markdown_copies_for_topics_or_projects(built: _Built):
    """The buttons lead to the originals, so no Markdown is written beside the pages."""
    for folder in ("topics", "projects"):
        assert list((built.site / folder).glob("*.html"))
        assert not list((built.site / folder).rglob("*.md"))


def test_site_built_outside_the_vault_offers_no_vault_download(built: _Built):
    """A published site has no vault button on any page."""
    pages = list(built.outside.rglob("*.html"))
    assert built.outside / "documents" / "guide" / "guide.html" in pages
    for page in pages:
        text = page.read_text(encoding="utf-8")
        assert "data-vault-file" not in text, page
        assert "Download part" not in text, page


def test_session_pages_keep_their_copy_and_same_site_download(built: _Built):
    """A session page still copies its Markdown and downloads the file shipped in the site."""
    pages = list((built.site / "sessions").glob("*/*.html"))
    assert len(pages) == 6
    for page in pages:
        text = page.read_text(encoding="utf-8")
        assert text.count(">Copy as markdown</button>") == 1
        downloads = [h for h, label in _ANCHOR.findall(text) if label == "Download .md"]
        assert len(downloads) == 1
        target = Path(os.path.normpath(page.parent / unquote(downloads[0])))
        assert target.is_relative_to(built.site / "sources") and target.is_file()
