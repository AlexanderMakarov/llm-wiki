"""Download .md links from a site page to the original file in the vault."""

from __future__ import annotations

import html
import os
from collections.abc import Sequence
from pathlib import Path

from llmwiki.path_names import ensure_under_root, href_segment

__all__ = ["vault_file_actions", "vault_file_href"]


def _path_in_vault(path: Path, vault_root: Path) -> Path | None:
    """Return ``path`` relative to the vault, or ``None`` when it resolves outside.

    The spelled path is preferred over the resolved one: a browser applies
    ``../`` to the URL text, so a symlink inside the vault keeps its own depth.
    """
    try:
        resolved = ensure_under_root(path, vault_root)
    except ValueError:
        return None
    spelled = Path(os.path.abspath(path))
    spelled_root = Path(os.path.abspath(vault_root))
    if spelled.is_relative_to(spelled_root):
        return spelled.relative_to(spelled_root)
    return resolved.relative_to(vault_root.resolve())


def vault_file_href(
    src: Path, page_path: Path, *, vault_root: Path, site_dir: Path
) -> str | None:
    """Return the relative, percent-encoded href from ``page_path`` to ``src``.

    ``None`` when the site or ``src`` resolves outside the vault, or ``src`` is
    not a file. Both ends are taken relative to the vault, so the href never
    names a folder above it.
    """
    if not src.is_file() or _path_in_vault(site_dir, vault_root) is None:
        return None
    src_rel = _path_in_vault(src, vault_root)
    page_rel = _path_in_vault(page_path, vault_root)
    if src_rel is None or page_rel is None:
        return None
    rel = Path(os.path.relpath(src_rel, page_rel.parent))
    return "/".join(href_segment(part) for part in rel.parts)


def vault_file_actions(hrefs: Sequence[str | None]) -> str:
    """Render the Download .md row, or an empty string when nothing is linkable.

    Pass one item per file of the page, ``None`` for a file that has no link:
    the other files keep their part numbers.
    """
    links = [
        f'<a class="btn" href="{html.escape(href, quote=True)}" download>'
        + (f"Download part {number} .md" if len(hrefs) > 1 else "Download .md")
        + "</a>"
        for number, href in enumerate(hrefs, start=1)
        if href
    ]
    if not links:
        return ""
    return f'<div class="session-actions" data-vault-file>{"".join(links)}</div>\n'
