"""The whole search, check, then open journey against one temporary vault.

The numbers are written out as the spec states them, not imported from the
code, so that loosening a limit fails here.

# @layer: integration
# @spec: 390-search-progressive-disclosure
"""

from __future__ import annotations

import re
from pathlib import Path

from llmwiki.build import build_site
from llmwiki.mcp import server

SESSION = "raw/sessions/2026-01-02T09-00-demo-long.md"
FOOTER = re.compile(r"\n\n\[(Lines? [^\n]*)\]\Z")


def _call(name: str, **args) -> str:
    result = server.handle_tools_call({"name": name, "arguments": args})
    assert result["isError"] is False, result
    return result["content"][0]["text"]


def _seed(root: Path) -> list[str]:
    """24 short pages and one long session with "anchor" only on line 840.
    Returns the session's lines."""
    concepts = root / "wiki" / "concepts"
    concepts.mkdir(parents=True)
    for n in range(24):
        extra = "".join(f"{word}\n" for i, word in enumerate(("alpha", "bravo", "delta")) if n == i)
        (concepts / f"Note{n:02d}.md").write_text(
            f'---\ntitle: "Note {n}"\ntype: concept\n---\n\nanchor point\n{extra}',
            encoding="utf-8")
    lines = [
        "---", 'title: "Long demo session"', "type: source", "project: demo",
        "slug: demo-long", "date: 2026-01-02", "---",
    ]
    lines += [f"entry {n} of the session" for n in range(len(lines) + 1, 3001)]
    lines[839] = "we dropped the anchor here"
    path = root / SESSION
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def test_search_page_through_open_at_a_line_and_count_it(tmp_path: Path, monkeypatch):  # @regression
    """An assistant gets short result pages, opens a listed session at the
    reported line, reads to its end, and the rebuilt site counts that search
    as the one of four that led to an opened page."""
    lines = _seed(tmp_path)
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "TELEMETRY_ENABLED", True)
    monkeypatch.setattr(server, "_RECORDERS", {})

    for word in ("alpha", "bravo", "delta"):
        _call("wiki_search", term=word)

    listed: list[str] = []
    session_line = None
    offset: int | None = 0
    while offset is not None:
        answer = _call("wiki_search", term="anchor", include_raw=True, offset=offset)
        assert len(answer) <= 6_000
        page = re.findall(r"^((?:wiki|raw)/\S+\.md) — ", answer, re.MULTILINE)
        assert 1 <= len(page) <= 10
        listed += page
        found = re.search(rf"^{re.escape(SESSION)} — .*\n  :(\d+): ", answer, re.MULTILINE)
        session_line = int(found.group(1)) if found else session_line
        more = re.search(r"repeat this search with offset=(\d+)", answer)
        offset = int(more.group(1)) if more else None
    assert sorted(listed) == sorted([SESSION] + [f"wiki/concepts/Note{n:02d}.md" for n in range(24)])
    assert session_line == 840

    text, args = "", {"start_line": session_line}
    for _ in range(10):  # the session takes a handful of parts
        answer = _call("wiki_read_page", path=SESSION, **args)
        assert len(answer) <= 20_000
        footer = FOOTER.search(answer)
        assert footer, "a partial read must say which lines it shows"
        if not text:
            assert answer.split("\n")[0] == "we dropped the anchor here"
        text += answer[: footer.start()]
        args = {k: int(v) for k, v in re.findall(r"(start_\w+)=(\d+)", footer.group(1))}
        if not args:
            break
    whole = text == "\n".join(lines[839:]) + "\n"  # a failing diff this long never ends
    assert whole, "the parts must join to the rest of the session, with no gaps or repeats"

    assert build_site(
        out_dir=tmp_path / "site",
        raw_dir=tmp_path / "raw",
        raw_sessions=tmp_path / "raw" / "sessions",
        wiki_dir=tmp_path / "wiki",
        synthesize=False,
    ) == 0
    analytics = (tmp_path / "site" / "analytics.html").read_text(encoding="utf-8")
    card = analytics.split("Searches opened</div>")[1].split("</div></div>")[0]
    assert 'token-stat-value">25%</div>' in card
    assert card.endswith(">1 of 4 searches")
