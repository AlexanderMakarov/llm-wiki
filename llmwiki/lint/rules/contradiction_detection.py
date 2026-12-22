"""contradiction_detection — one info summary of ``## Contradictions`` sections (#452).

No step checks a source against existing wiki content yet (#454), so this
rule never guesses from wording. It compares each section to the fixed
sentence in :mod:`llmwiki.contradictions` and reports, at ``info``:

- source pages with no (or an empty) section — *missing*;
- any page whose non-empty section is not the fixed sentence — *to review*.

Stub / pending-sentinel source pages are skipped (``stub_source_pages`` owns
them). The rule emits one summary finding per run, never one per page.
"""

from __future__ import annotations

from typing import Any

from llmwiki.contradictions import NOT_CHECKED_SENTENCE, classify_contradictions
from llmwiki.lint import LintRule, register
from llmwiki.synth.pipeline import _is_stub_page

#: How many page paths the summary message names.
_MAX_LISTED_PAGES = 5


@register
class ContradictionDetection(LintRule):
    """Count pages whose ``## Contradictions`` section is missing or needs review."""

    name = "contradiction_detection"
    severity = "info"

    def run(self, pages, *, llm_callback=None):
        del llm_callback  # unused; kept so every rule shares one run() signature
        missing: list[str] = []
        review: list[str] = []
        for rel, page in pages.items():
            is_source = page["meta"].get("type") == "source"
            if is_source and _is_stub_page(page["body"]):
                continue
            status = classify_contradictions(page["body"])
            if status == "review":
                review.append(rel)
            elif status == "missing" and is_source:
                missing.append(rel)
        if not missing and not review:
            return []
        return [self._summary(missing, review)]

    def _summary(self, missing: list[str], review: list[str]) -> dict[str, Any]:
        affected = sorted(missing + review)
        listed = ", ".join(affected[:_MAX_LISTED_PAGES])
        more = len(affected) - _MAX_LISTED_PAGES
        if more > 0:
            listed += f" and {more} more"
        return {
            "rule": self.name,
            "severity": self.severity,
            "page": "",
            "message": (
                f"{len(missing)} source page(s) missing ## Contradictions, "
                f"{len(review)} page(s) to review (section is not "
                f"{NOT_CHECKED_SENTENCE!r}): {listed}"
            ),
        }
