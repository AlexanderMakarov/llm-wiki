"""Download .md links from a site page to the original vault file.

# @spec: 433-download-md-all-pages
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote

import pytest

from llmwiki.render.js import JS
from llmwiki.render.page_actions import vault_file_actions, vault_file_href


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    """A vault with one entity page and an empty site folder."""
    root = tmp_path / "vault"
    (root / "wiki" / "entities").mkdir(parents=True)
    (root / "site" / "topics").mkdir(parents=True)
    (root / "wiki" / "entities" / "Foo.md").write_text("# Foo\n", encoding="utf-8")
    return root


def _href(root: Path, src: Path, site: Path | None = None) -> str | None:
    site = site or root / "site"
    return vault_file_href(
        src, site / "topics" / "foo.html", vault_root=root, site_dir=site
    )


def _open_from(page_dir: Path, href: str) -> Path:
    """The file a browser opens: `../` is applied to the address text, not the disk."""
    return Path(os.path.normpath(page_dir / unquote(href)))


@pytest.mark.parametrize(
    ("name", "encoded"),
    [
        ("Foo.md", "Foo.md"),
        ("My Notes.md", "My%20Notes.md"),
        ("C# tips.md", "C%23%20tips.md"),
        ("Заметка.md", "%D0%97%D0%B0%D0%BC%D0%B5%D1%82%D0%BA%D0%B0.md"),
    ],
)
def test_href_is_encoded_and_opens_the_original(vault: Path, name: str, encoded: str):
    """The link leads to the original file whatever characters its name holds."""
    src = vault / "wiki" / "entities" / name
    src.write_text("text", encoding="utf-8")
    href = _href(vault, src)
    assert href == f"../../wiki/entities/{encoded}"
    assert _open_from(vault / "site" / "topics", href) == src


def test_missing_file_has_no_href(vault: Path):
    """A file that is not on disk, or is a folder, gets no link."""
    assert _href(vault, vault / "wiki" / "entities" / "Gone.md") is None
    assert _href(vault, vault / "wiki" / "entities") is None


def test_site_outside_the_vault_has_no_href(vault: Path, tmp_path: Path):
    """A site built elsewhere does not link to, or name, the vault."""
    src = vault / "wiki" / "entities" / "Foo.md"
    assert _href(vault, src, tmp_path / "public") is None


def test_site_symlinked_out_of_the_vault_has_no_href(vault: Path, tmp_path: Path):
    """A site folder that only looks like it is inside the vault gets no links."""
    (tmp_path / "public").mkdir()
    (vault / "linked-site").symlink_to(tmp_path / "public", target_is_directory=True)
    src = vault / "wiki" / "entities" / "Foo.md"
    assert _href(vault, src, vault / "linked-site") is None


def test_file_symlinked_out_of_the_vault_has_no_href(vault: Path, tmp_path: Path):
    """A page that is a symlink to a file outside the vault gets no link."""
    outside = tmp_path / "private.md"
    outside.write_text("private", encoding="utf-8")
    src = vault / "wiki" / "entities" / "Linked.md"
    src.symlink_to(outside)
    assert _href(vault, src) is None


def test_site_symlinked_inside_the_vault_keeps_the_address_depth(vault: Path):
    """The link works at the address the site was built for, not at the symlink's target."""
    (vault / "out" / "deep" / "site" / "topics").mkdir(parents=True)
    site = vault / "linked-site"
    site.symlink_to(vault / "out" / "deep" / "site", target_is_directory=True)
    src = vault / "wiki" / "entities" / "Foo.md"
    href = _href(vault, src, site)
    assert href is not None
    assert _open_from(site / "topics", href) == src


def test_vault_reached_through_a_symlink_never_names_outside_folders(
    vault: Path, tmp_path: Path
):
    """Mixing the vault's real path and its symlink still gives the short in-vault path."""
    alias = tmp_path / "alias"
    alias.symlink_to(vault, target_is_directory=True)
    src = alias / "wiki" / "entities" / "Foo.md"
    assert _href(alias, src, vault / "site") == "../../wiki/entities/Foo.md"


def test_one_file_gets_one_plain_button():
    """A page with one file shows a single Download .md button."""
    assert vault_file_actions(["a.md"]) == (
        '<div class="session-actions" data-vault-file>'
        '<a class="btn" href="a.md" download>Download .md</a></div>\n'
    )


def test_unlinkable_part_does_not_renumber_the_others():
    """When one part has no link, the other parts keep their own numbers."""
    out = vault_file_actions(["a.md", None, "c.md"])
    assert re.findall(r'href="([^"]+)" download>([^<]+)<', out) == [
        ("a.md", "Download part 1 .md"),
        ("c.md", "Download part 3 .md"),
    ]


@pytest.mark.parametrize("hrefs", [[], [None], [None, None]])
def test_nothing_to_link_renders_nothing(hrefs: list[str | None]):
    """A page without a linkable file has no button row."""
    assert vault_file_actions(hrefs) == ""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not on PATH")
@pytest.mark.parametrize(
    ("protocol", "display"), [("file:", "flex"), ("http:", "none"), ("https:", "none")]
)
def test_rows_are_hidden_unless_opened_from_disk(
    tmp_path: Path, protocol: str, display: str
):
    """A page opened from a web server hides every vault link row."""
    start = JS.index("function hideVaultFileLinks(")
    end = JS.index("\n// ───", start)
    script = tmp_path / "hide.js"
    script.write_text(
        'var rows = [{style: {display: "flex"}}, {style: {display: "flex"}}];\n'
        f"var location = {{protocol: {json.dumps(protocol)}}};\n"
        "var document = {\n"
        "  addEventListener: function (name, run) { run(); },\n"
        '  querySelectorAll: function (q) { return q === "[data-vault-file]" ? rows : []; }\n'
        "};\n"
        + JS[start:end]
        + "\nconsole.log(JSON.stringify(rows.map(function (r) { return r.style.display; })));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout) == [display, display]
