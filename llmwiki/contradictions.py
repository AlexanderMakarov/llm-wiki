"""The ``## Contradictions`` section contract shared by synth and lint (#452).

No step compares a source against existing wiki content yet (#454), so a
page that records no conflict carries one fixed sentence saying so. Anything
else in the section is a recorded conflict, or model wording, for a person to
review. Classification is an exact string comparison: no wording is judged.
"""

from __future__ import annotations

import re
from typing import Literal

#: The only "nothing recorded" body a ``## Contradictions`` section may hold.
NOT_CHECKED_SENTENCE = "Not checked against existing wiki content."

#: ``ok`` = the fixed sentence; ``missing`` = no section or an empty one;
#: ``review`` = any other body.
SectionStatus = Literal["ok", "missing", "review"]

_HEADING_RE = re.compile(r"^##[ \t]+contradictions[ \t\r]*$", re.IGNORECASE)
_H2_RE = re.compile(r"^##[ \t]")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_LIST_MARKER_RE = re.compile(r"^[-*+][ \t]+")


def section_span(body: str) -> tuple[int, int] | None:
    """Offsets of the first ``## Contradictions`` section body, or None if absent.

    The span starts right after the heading text and ends where the next
    ``## `` heading line starts (or at the end of ``body``). The heading
    matches like the chunk stitcher's: any spaces or tabs after ``##``, any
    letter case, and never inside a fenced code block.
    """
    fence: str | None = None
    start: int | None = None
    offset = 0
    for line in body.splitlines(keepends=True):
        text = line.rstrip("\n")
        fence_match = _FENCE_RE.match(text)
        if fence_match:
            marker = fence_match.group(1)[0]
            fence = marker if fence is None else (None if fence == marker else fence)
        elif fence is None and _H2_RE.match(text):
            if start is not None:
                return start, offset
            if _HEADING_RE.match(text):
                start = offset + len(text)
        offset += len(line)
    return None if start is None else (start, len(body))


def contradictions_section(body: str) -> str | None:
    """Body text of the first ``## Contradictions`` section, or None if absent."""
    span = section_span(body)
    return body[span[0]:span[1]] if span else None


def is_not_checked_sentence(text: str) -> bool:
    """True when ``text`` is exactly the fixed sentence.

    Surrounding whitespace and one leading list marker (``-``, ``*``, ``+``)
    are ignored.
    """
    stripped = _LIST_MARKER_RE.sub("", text.strip(), count=1).strip()
    return stripped == NOT_CHECKED_SENTENCE


def classify_contradictions(body: str) -> SectionStatus:
    """Classify a page body's ``## Contradictions`` section."""
    section = contradictions_section(body)
    if section is None or not section.strip():
        return "missing"
    return "ok" if is_not_checked_sentence(section) else "review"
