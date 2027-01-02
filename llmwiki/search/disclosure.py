"""How much of a search result or a page one answer shows (#390).

Pure functions, no I/O. :func:`fit_hits` cuts a match result into pages of
hits, and :func:`render_read` cuts a long text into parts. The caller gets the
rest by asking again from the position the answer names.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from llmwiki.search.scoring import MatchedPage, extract_snippet

#: Most results in one search answer.
HITS_PER_PAGE = 10
#: Matching lines shown per result.
LINES_PER_HIT = 2
#: Window around the match in a shown line.
LINE_CHARS = 200
#: Whole search answer, footer included.
SEARCH_CHARS = 6_000
#: Whole read answer, footer included.
READ_CHARS = 20_000

# A title, an echoed term and a frontmatter kind have no length limit of their
# own. Cutting them is what guarantees that one result fits SEARCH_CHARS.
_LABEL_CHARS = 200
_KIND_CHARS = 40
# Kept free for the separator and footer of a partial read.
_READ_FOOTER_CHARS = 200


def clip(text: str, limit: int = _LABEL_CHARS) -> str:
    """Return ``text`` cut to ``limit`` characters, marking a cut with ``…``."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def clip_kind(kind: str) -> str:
    """Return a page kind cut to the length shown beside a result."""
    return clip(kind, _KIND_CHARS)


@dataclass(frozen=True, slots=True)
class ShownLine:
    """One matching line of a search result."""

    number: int
    text: str
    #: Where to start reading in the line. Above 0 only when a read from the
    #: start of the line would end before the match.
    start_char: int = 0


def shown_lines(page: MatchedPage, term: str) -> tuple[list[ShownLine], int]:
    """Return the matching lines to show for ``page`` and how many more it has."""
    # A matched line may hold only the start of a very long term.
    token = term.lower()[: LINE_CHARS // 2]
    lines = []
    for i, (num, text) in enumerate(page.lines[:LINES_PER_HIT]):
        start = page.starts[i] if i < len(page.starts) else 0
        out_of_reach = start + len(term) > READ_CHARS - _READ_FOOTER_CHARS
        lines.append(ShownLine(
            number=num,
            text=extract_snippet(text, [token], max_chars=LINE_CHARS),
            start_char=max(0, start - LINE_CHARS // 2) if out_of_reach else 0,
        ))
    return lines, len(page.lines) - len(lines)


def fit_hits(
    pages: Sequence[MatchedPage],
    *,
    offset: int,
    render: Callable[[Sequence[MatchedPage], int | None], str],
) -> tuple[str, list[MatchedPage]]:
    """Render as many results from ``offset`` as one answer may hold.

    ``render`` receives the results to show and the offset of the next page
    (``None`` when these are the last). Returns its text and those results.
    """
    shown = list(pages[offset : offset + HITS_PER_PAGE])
    while True:
        end = offset + len(shown)
        answer = render(shown, end if end < len(pages) else None)
        if len(answer) <= SEARCH_CHARS or len(shown) <= 1:
            return answer, shown
        shown.pop()


@dataclass(frozen=True, slots=True)
class TextPart:
    """A run of whole lines, or a slice of one line longer than the limit."""

    text: str
    first_line: int
    last_line: int
    total_lines: int
    #: Where the next part starts; ``None`` at the end of the text.
    next_line: int | None
    next_char: int = 0


def cut_text(text: str, *, start_line: int, start_char: int, limit: int) -> TextPart:
    """Cut at most ``limit`` characters from ``text``, stopping at a line break.

    Lines are numbered from 1 by ``str.splitlines``, the rule ``match_page``
    uses. Only a line that is itself over the limit is cut inside. Raises
    ``ValueError`` when the start lies outside the text.
    """
    lines = text.splitlines(keepends=True)
    total = len(lines)
    if start_line > max(total, 1):
        raise ValueError(
            f"start_line={start_line} is past the end: the page has {total} line(s)"
        )
    first = lines[start_line - 1] if lines else ""
    if start_char and start_char >= len(first):
        raise ValueError(
            f"start_char={start_char} is past the end of line {start_line}, "
            f"which has {len(first)} character(s)"
        )
    rest = first[start_char:]
    if len(rest) > limit:
        return TextPart(
            text=rest[:limit],
            first_line=start_line,
            last_line=start_line,
            total_lines=total,
            next_line=start_line,
            next_char=start_char + limit,
        )
    parts = [rest]
    size = len(rest)
    last = start_line
    for line in lines[start_line:]:
        if size + len(line) > limit:
            break
        parts.append(line)
        size += len(line)
        last += 1
    return TextPart(
        text="".join(parts),
        first_line=start_line,
        last_line=last,
        total_lines=total,
        next_line=last + 1 if last < total else None,
    )


def render_read(text: str, *, start_line: int = 1, start_char: int = 0) -> str:
    """Return ``text`` from the given position, in at most ``READ_CHARS``.

    A text that fits and is read from its start comes back unchanged. Any
    other answer ends with a blank line and a footer naming the lines shown
    and how to continue. Raises ``ValueError`` like :func:`cut_text`.
    """
    if start_line == 1 and start_char == 0 and len(text) <= READ_CHARS:
        return text
    part = cut_text(
        text,
        start_line=start_line,
        start_char=start_char,
        limit=READ_CHARS - _READ_FOOTER_CHARS,
    )
    if part.first_line == part.last_line:
        where = f"Line {part.first_line} of {part.total_lines}"
    else:
        where = f"Lines {part.first_line}–{part.last_line} of {part.total_lines}"
    if part.next_line is None:
        tail = "End of page."
    else:
        tail = f"To continue, call wiki_read_page with start_line={part.next_line}"
        if part.next_char:
            where += f", up to character {part.next_char}"
            tail += f" and start_char={part.next_char}"
        tail += "."
    return f"{part.text}\n\n[{where}. {tail}]"
