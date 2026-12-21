"""Filler-vs-real precision of `contradiction_detection` (#150, R7).

Two demo pages defeated the rule: `None evident.` was not a recognised
"nothing to record" synonym, and a *hypothetical* conflict ("claims that
could conflict with prior wiki entries") read as a recorded one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llmwiki.lint.rules import ContradictionDetection

# Verbatim ## Contradictions bodies from the committed demo vault.
DEMO_CONFIGURATION_REFERENCE_01 = (
    "None evident. (This is a reference document; contradictions with actual "
    "behavior should be noted when discovered.)"
)
DEMO_CLI_REFERENCE_07 = (
    "None identified. The document is reference material establishing CLI "
    "specifications and design rationale rather than making claims that could "
    "conflict with prior wiki entries."
)
# The genuine finding the rule correctly caught, before the docs were fixed.
DEMO_01_INSTALLATION_REAL = (
    '- **Python version requirement mismatch:** The frontmatter declares "Python '
    '3.12+" as a requirement, but Step 1 explicitly states "expect 3.9 or newer" '
    "and the troubleshooting section confirms ≥3.9 as sufficient. The documented "
    "requirement (3.9+) is less strict than the stated minimum (3.12+)."
)
# The replacement wording, now that docs/tutorials/01-installation.md agrees.
DEMO_01_INSTALLATION_FIXED = (
    "None identified. The tutorial's header, its verification step, and its "
    "troubleshooting section all state Python 3.12 as the minimum, matching what "
    "the project requires."
)


def _page(section_body: str) -> dict:
    body = f"## Contradictions\n{section_body}\n"
    return {
        "path": Path("x"),
        "rel": "x.md",
        "text": f"---\ntitle: A\n---\n{body}",
        "meta": {"title": "A"},
        "body": body,
    }


def _run(section_body: str) -> list[dict]:
    return ContradictionDetection().run({"x.md": _page(section_body)})


@pytest.mark.parametrize("section", [
    DEMO_CONFIGURATION_REFERENCE_01,
    DEMO_CLI_REFERENCE_07,
    DEMO_01_INSTALLATION_FIXED,
])
def test_demo_sections_are_filler(section):
    assert _run(section) == []


@pytest.mark.parametrize("section", [
    "None evident.",
    "*(None evident)*",
    "None evident in this session.",
    "None evident. This page is a reference document.",
])
def test_none_evident_is_filler(section):
    assert _run(section) == []


@pytest.mark.parametrize("modal", ["could", "would", "might", "may"])
def test_modal_conflict_is_hypothetical(modal):
    section = (
        "None identified. The document makes no claims that "
        f"{modal} conflict with prior wiki entries."
    )
    assert _run(section) == []


@pytest.mark.parametrize("modal", ["could", "would", "might", "may"])
def test_modal_conflict_without_negation_is_hypothetical(modal):
    section = f"None identified. Future edits {modal} conflict with prior guidance."
    assert _run(section) == []


def test_real_contradiction_still_flagged():
    """The genuine 01-installation finding must survive the precision fixes."""
    assert len(_run(DEMO_01_INSTALLATION_REAL)) == 1


def test_filler_opening_then_real_conflict_still_flagged():
    section = (
        "None in the summary. However, this page contradicts prior guidance: "
        "it says the default is 3 while [[Config]] says the default is 5."
    )
    assert len(_run(section)) == 1


def test_present_tense_conflict_still_flagged():
    """A recorded (non-modal) conflict is unaffected by the modal negators."""
    section = "This page conflicts with prior guidance on the default threshold."
    assert len(_run(section)) == 1


# Document synthesis (#308) listed every pair it checked, then cleared each one.
# Verbatim bullets from a demo docs re-synth.
DOC_CLI_REFERENCE_CHECKS = (
    "- The `sync` section says \"There is no `sync --dry-run`,\" but the `add` "
    "section says `add --dry-run` previews intake, which is consistent; no "
    "conflict recorded.\n"
    "- The `candidates` section says `--slug` on `discard` accepts `--redirect`, "
    "while the `candidates` flag table says `--redirect` is for `discard` only. "
    "Both agree, so no conflict is recorded."
)
DOC_CLI_REFERENCE_DIFFERENT_SOURCES = (
    "- The `add` section says the default outcome is that no `wiki/sources/` "
    "pages are created, while the `all` section says `sync` → `synth` → `build` "
    "runs by default. These are separate commands with separate defaults and "
    "are consistent.\n"
    "- The `sync` section says notes intake still needs `enabled: true`, while "
    "the `--adapter` row says the default loads every coding-agent source. These "
    "two statements describe different sources and are not in conflict."
)

DOC_CONFIGURATION_CHECKS = (
    "- The `synthesis.claude` section says lean mode is on by default, and the "
    "budget table lists \"Claude, `lean` on (default)\". No conflict; omitted.\n"
    "- The `cursor_cli` lean set is described as \"ask + sandbox plus a tiny "
    "`--allowed-tools` allowlist\" while the budget table says Cursor CLI is "
    "\"never lean.\" These are two separate senses and the document does not "
    "call them incompatible, so no entry is recorded."
)
DOC_CLI_REFERENCE_GAP = (
    "- The `add` section says a converted document is capped at 512 KiB, while "
    "the same section says every new import lands as one complete file. The "
    "document does not state the size limit there, so this is a documentation "
    "gap rather than a conflict and is left as written.\n"
    "- The `migrate` section lists `migrate state` as a one-time migration, "
    "while the `remove` section describes the same rebuild as automatic. Both "
    "statements can hold together, so no contradiction is recorded."
)
# A real internal conflict the re-synth kept: the count and the list disagree.
DOC_SLASH_COMMANDS_REAL = (
    "- The page says `/wiki-init` seeds \"nine navigation files,\" and lists "
    "six names (internal). This is a count-versus-list mismatch; the document "
    "does not name the remaining three."
)


@pytest.mark.parametrize("section", [
    DOC_CLI_REFERENCE_CHECKS,
    DOC_CLI_REFERENCE_DIFFERENT_SOURCES,
    DOC_CONFIGURATION_CHECKS,
    DOC_CLI_REFERENCE_GAP,
])
def test_bullets_that_each_disclaim_a_conflict_are_filler(section):
    assert _run(section) == []


def test_one_real_bullet_among_disclaimed_checks_is_flagged():
    section = DOC_CLI_REFERENCE_CHECKS + "\n" + (
        "- The wizard text says the default job is Maintain, while the "
        "`--job` row says the default is `ingest`."
    )
    assert len(_run(section)) == 1


def test_count_versus_list_mismatch_is_flagged():
    assert len(_run(DOC_SLASH_COMMANDS_REAL)) == 1


@pytest.mark.parametrize("section", [
    "- Both agree on the default, but section 3 says the limit is 10 while "
    "section 7 says the limit is 20.",
    "- The FAQ does not contradict the intro, but it contradicts [[Config]] on "
    "the default port (8080 vs 9090).",
    "- There is no conflict here in the tables; however the prose says nine "
    "files while the list has six.",
    "- Section 2 says required, while Section 5 says optional. The table is "
    "consistent with Section 2 only if transfers are excluded.",
    "- This is not a conflict of wording: the header says Python 3.12 while the "
    "install step says 3.9.",
    "- The count is consistent in the intro, yet the list names six files while "
    "the heading says nine (internal).",
    "- The claims can hold together only if the cache is disabled, which the "
    "doc forbids.",
    "- The two fee tables are consistent.\n\nHowever, this page contradicts "
    "prior guidance: it says the default is 3 while [[Config]] says 5.",
])
def test_disclaimer_followed_by_a_real_conflict_is_flagged(section):
    assert len(_run(section)) == 1
