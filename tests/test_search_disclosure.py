"""Limits on one search answer and one page read.

The MCP tests drive the same rules through the server; these cover the inputs
that are hard to reach there.

# @spec: 390-search-progressive-disclosure
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llmwiki.mcp import server
from llmwiki.search.disclosure import (
    LINE_CHARS,
    LINES_PER_HIT,
    READ_CHARS,
    SEARCH_CHARS,
    cut_text,
    render_read,
    shown_lines,
)
from llmwiki.search.scoring import MatchedPage


@pytest.mark.parametrize("fmt", ["text", "json"])
@pytest.mark.parametrize("char", ["x", "я", "\x01", "\U000e0001"],
                         ids=["ascii", "cyrillic", "control", "unprintable"])
def test_one_result_with_everything_long_fits_the_search_limit(
    tmp_path: Path, monkeypatch, char: str, fmt: str,
):
    """A long term, title, kind and line cannot push an answer over the limit."""
    page = tmp_path / "wiki" / ("d" * 200) / f"{'p' * 200}.md"
    page.parent.mkdir(parents=True)
    term = char * 3000
    page.write_text(
        f"---\ntitle: {char * 3000}\ntype: {char * 3000}\n---\n" + f"{term} tail\n" * 5,
        encoding="utf-8",
    )
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    answer = server.tool_wiki_search({"term": term, "format": fmt})["content"][0]["text"]
    assert f"{'p' * 200}.md" in answer
    assert len(answer) <= SEARCH_CHARS


def test_shown_line_keeps_the_match_in_view():
    """Cutting a 400-character match window to the shorter one keeps the word."""
    line = "a" * 180 + " Needle " + "b" * 200
    page = MatchedPage("wiki/a.md", "A", False, ((7, line), (8, "needle"), (9, "needle")))
    lines, more = shown_lines(page, "NEEDLE")
    assert len(lines) == LINES_PER_HIT and more == 1
    assert lines[0].number == 7 and "Needle" in lines[0].text
    assert len(lines[0].text) <= LINE_CHARS + 2  # a cut mark on each side


@pytest.mark.parametrize("text", [
    "ab\ncd\n\nef",
    "a\r\nb\x0cc\u2028d\x85e\n",
    "0123456789" * 5,
    "ab\n" + "0123456789" * 3 + "\ncd\n",
    "0123456\n" * 4,  # lines exactly as long as the limit
    "01234567\n" * 3,  # only the line break is over it
    "\n" * 20,
])
def test_joined_parts_equal_the_text(text: str):
    """Following the parts gives back every character once, whatever the breaks."""
    joined, line, char, steps = "", 1, 0, 0
    while line is not None:
        part = cut_text(text, start_line=line, start_char=char, limit=8)
        assert 0 < len(part.text) <= 8
        assert part.total_lines == len(text.splitlines())
        assert part.text.startswith(text.splitlines(keepends=True)[line - 1][char:][:8])
        joined += part.text
        line, char = part.next_line, part.next_char
        steps += 1
        assert steps <= len(text)
    assert joined == text


def test_part_stops_at_a_line_break_when_one_fits():
    part = cut_text("abc\ndef\nghi\n", start_line=1, start_char=0, limit=10)
    assert (part.text, part.last_line, part.next_line, part.next_char) == ("abc\ndef\n", 2, 3, 0)


@pytest.mark.parametrize("size", [0, 1, READ_CHARS])
def test_text_within_the_read_limit_is_unchanged(size: int):
    assert render_read("я" * size) == "я" * size


def test_text_one_over_the_read_limit_comes_in_parts():
    answer = render_read("я" * (READ_CHARS + 1))
    assert len(answer) <= READ_CHARS
    assert "start_line=1 and start_char=" in answer


def test_reading_from_a_later_line_always_names_the_range():
    assert render_read("a\nb\nc\n", start_line=2) == "b\nc\n\n\n[Lines 2–3 of 3. End of page.]"
