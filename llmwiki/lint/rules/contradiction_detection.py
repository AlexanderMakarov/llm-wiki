"""contradiction_detection — flag pages with non-empty ## Contradictions sections.

Structural only: synthesis often emits a `## Contradictions` heading with
filler ("None identified.", etc.). Those are skipped so the rule surfaces
real recorded contradictions, not boilerplate.
"""

from __future__ import annotations

import re

from llmwiki.lint import LintRule, register

_SECTION_RE = re.compile(
    r"## Contradictions\n(.*?)(?:\n## |\Z)",
    re.DOTALL,
)

# Strip markdown emphasis / list markers, then collapse whitespace.
_FILLER_MARKUP_RE = re.compile(
    r"[*_`~\[\]()]+|^\s*[-*+]\s+|^\s*\d+\.\s+",
    re.MULTILINE,
)

# Synonyms that mean "nothing to record" after `none`.
_NONE_SYNONYMS = (
    r"identified|identifiable|detected|found|noted|apparent|known|observed|"
    r"recorded|applicable|seen|introduced|flagged|raised|surfaced|spotted|"
    r"evident"
)

# Exact short placeholder lines (after normalize).
_FILLER_EXACT_RE = re.compile(
    r"^(?:"
    r"none"
    r"|none\s+(?:directly\s+)?(?:" + _NONE_SYNONYMS + r")"
    r"(?:\s+(?:in|from|with|within|against|relative\s+to|by)\b.*)?"
    r"|none\s*[—\-–]\s*no\s+claims\s+were\s+made(?:\s+in\s+this\s+session)?"
    r"|no\s+claims?\s+were\s+made(?:\s+in\s+this\s+session)?"
    r"|no\s+contradictions?"
    r"|n/?a"
    r")\.?$",
    re.IGNORECASE,
)

# Body opens as a negative stub ("None identified. This is a reference…").
# Deliberately does NOT match "None of the earlier claims hold…".
_FILLER_OPENING_RE = re.compile(
    r"^(?:"
    r"n/?a\b"
    r"|no\s+claims?\s+were\s+made\b"
    r"|no\s+contradictions?\b"
    r"|none\s+against\b"
    r"|none(?:\s*$|[.!?,;:]|"
    r"\s+(?:directly\s+)?(?:" + _NONE_SYNONYMS + r")\b|"
    r"\s*[—\-–])"
    r")",
    re.IGNORECASE,
)

# Affirmative conflict cues — keep the section flagged when present.
# Avoid bare "conflict with existing" — synthesis filler often says
# "does not conflict with existing wiki entries".
# Avoid bare `vs.` — filler often contrasts design modes ("unrestricted vs.
# restricted") without recording a wiki contradiction.
# `(?<!than )` skips "rather than conflicts with prior…".
_AFFIRMATIVE_CUE_RE = re.compile(
    r"(?:"
    r"contradicts\s+(?:earlier|prior|the\b|\[\[)"
    r"|while\s+others"
    r"|user\s+assumption"
    r"|receives\s+contradictory"
    r"|(?<!than )conflicts?\s+with\s+(?:earlier|prior)\b"
    r"|says\s+.+\s+while\s+.+\s+says"
    r")",
    re.IGNORECASE,
)

# Negators that cancel an affirmative cue in the same clause (#86).
# `\bno\b` does not match inside `None` (single word token).
# Modals (`could`, `would`, `might`, `may`) mark the conflict as hypothetical
# ("claims that could conflict with prior entries"), not recorded (#150).
_NEGATOR_RE = re.compile(
    r"\b(?:no|not|never|nor|without|could|would|might|may|\w+n't)\b",
    re.IGNORECASE,
)

# A bullet that declares itself not a conflict ("These are consistent.",
# "no conflict is recorded", "not in conflict"). Document synthesis lists the
# checks it ran even when every pair agreed; such a bullet records nothing.
_SELF_NEGATING_BULLET_RE = re.compile(
    r"\b(?:"
    r"no\s+(?:real\s+|direct\s+|internal\s+)?(?:conflict|contradiction)s?\s+"
    r"(?:is\s+|was\s+)?(?:recorded|found|here)"
    r"|no\s+real\s+contradiction"
    r"|no\s+(?:conflict|contradiction)(?=\s*[;.])"
    r"|no\s+entry\s+is\s+recorded"
    r"|rather\s+than\s+a\s+(?:direct\s+)?(?:conflict|contradiction)"
    r"|can\s+(?:both\s+)?hold\s+together"
    r"|not\s+(?:a\s+|in\s+)?(?:direct\s+)?(?:conflict|contradictory)"
    r"|does\s+not\s+contradict"
    r"|(?:are|is)\s+consistent"
    r"|consistent\s+as\s+(?:written|stated)"
    r"|(?:these|both)\s+agree"
    r")\b",
    re.IGNORECASE,
)

_BULLET_SPLIT_RE = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)

# After a bullet's last disclaimer, any of these means it goes on to state a
# conflict ("Both agree on X, but section 3 says 10…"), so it is not filler.
_CONTRAST_AFTER_DISCLAIMER_RE = re.compile(
    r"\b(?:but|however|yet|though|although|while|whereas|except|unless|only\s+if)\b|:",
    re.IGNORECASE,
)

# Max chars to look back for a negator before an affirmative cue. Bounds
# run-on clauses so a distant "does not …" cannot suppress a later real cue.
_NEGATOR_LOOKBACK = 60


def _normalize_filler_line(line: str) -> str:
    text = _FILLER_MARKUP_RE.sub("", line)
    return " ".join(text.split()).strip()


def _has_unnegated_affirmative_cue(text: str) -> bool:
    """True when a conflict cue appears outside a negated clause.

    Synthesis filler often embeds cue vocabulary inside negation
    ("does not conflict with prior…", "no claims that conflict…").
    Those must not defeat the filler-opening check (#86).
    """
    for match in _AFFIRMATIVE_CUE_RE.finditer(text):
        clause_start = 0
        for i in range(match.start() - 1, -1, -1):
            if text[i] in ".!?;":
                clause_start = i + 1
                break
        window_start = max(clause_start, match.start() - _NEGATOR_LOOKBACK)
        if not _NEGATOR_RE.search(text[window_start:match.start()]):
            return True
    return False


def _bullet_self_negates(bullet: str) -> bool:
    """True when the bullet closes on a disclaimer with nothing contrasting after it."""
    matches = list(_SELF_NEGATING_BULLET_RE.finditer(bullet))
    if not matches:
        return False
    return not _CONTRAST_AFTER_DISCLAIMER_RE.search(bullet[matches[-1].end():])


def _every_bullet_self_negates(section: str) -> bool:
    """True when the section is only bullets and each one disclaims a conflict.

    Any line outside a bullet (a paragraph after the list) is left to the
    whole-section checks, so it can still record a real conflict.
    """
    lines = [ln for ln in section.splitlines() if ln.strip()]
    if not lines or any(
        not _BULLET_SPLIT_RE.match(ln) and not ln.startswith((" ", "\t"))
        for ln in lines
    ):
        return False
    bullets = [b for b in _BULLET_SPLIT_RE.split(section) if b.strip()]
    return all(_bullet_self_negates(b) for b in bullets)


def _is_filler_contradictions_body(section: str) -> bool:
    """True when the section is placeholder text, not a real conflict."""
    lines = [_normalize_filler_line(ln) for ln in section.splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        return True
    if _every_bullet_self_negates(section):
        return True
    whole = " ".join(lines)
    # Affirmative cues only defeat filler when they sit outside negation.
    if _has_unnegated_affirmative_cue(whole):
        return False
    if _FILLER_OPENING_RE.match(whole):
        return True
    return all(_FILLER_EXACT_RE.match(ln) for ln in lines)


@register
class ContradictionDetection(LintRule):
    """Flag pages whose ## Contradictions section records a real conflict."""

    name = "contradiction_detection"
    severity = "warning"

    def run(self, pages, *, llm_callback=None):  # llm_callback kept for back-compat
        del llm_callback  # unused — reserved / legacy kwarg
        issues = []
        for rel, page in pages.items():
            if "## Contradictions" not in page["body"]:
                continue
            section_match = _SECTION_RE.search(page["body"])
            if not section_match:
                continue
            body = section_match.group(1).strip()
            if not body or _is_filler_contradictions_body(body):
                continue
            issues.append({
                "rule": self.name,
                "severity": "warning",
                "page": rel,
                "message": "page has ## Contradictions section — review required",
            })
        return issues
