"""Acceptance: ``## Contradictions`` is honest and never fails a run (#452, v2.5.0).

# @layer: e2e
# @spec: 452-contradictions-v250
# @regression

AC map (functional-spec R1-R5). Unit-level coverage lives in
``tests/test_lint_rules.py`` (rule), ``tests/synth/test_pipeline.py``
(``_ensure_contradictions``, session path) and
``tests/test_document_synth_prompt.py`` (prompt text). The demo gate (R3,
third AC) is ``tests/test_demo_gate.py``. This module adds the whole-feature
paths: document synth, the lint CLI in strict mode, v2.4.0 vaults, guidance.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llmwiki.cli import build_parser
from llmwiki.contradictions import NOT_CHECKED_SENTENCE
from llmwiki.synth.base import BaseSynthesizer
from llmwiki.synth.pipeline import synthesize_new_sessions

REPO_ROOT = Path(__file__).resolve().parent.parent

_DOC = "---\ntitle: \"Doc\"\nslug: doc-one\n---\n\n# Doc\n\nIt says A here. Later it says not-A.\n"


class _Backend(BaseSynthesizer):
    """Backend returning a fixed page body so the pipeline's own post-processing is what's tested."""

    name = "fixed"

    def __init__(self, body: str) -> None:
        self._body = body

    def is_available(self) -> bool:
        return True

    def synthesize_source_page(self, raw_body, meta, prompt_template, **_kwargs):
        return self._body


def _synth_doc(tmp_path: Path, body: str) -> str:
    docs = tmp_path / "raw" / "docs"
    docs.mkdir(parents=True)
    (docs / "doc-one.md").write_text(_DOC, encoding="utf-8")
    sources = tmp_path / "wiki" / "sources"
    sources.mkdir(parents=True)
    log = tmp_path / "wiki" / "log.md"
    log.write_text("# Log\n", encoding="utf-8")
    summary = synthesize_new_sessions(
        backend=_Backend(body), raw_dir=tmp_path / "raw" / "sessions",
        docs_dir=docs, wiki_sources_dir=sources, log_path=log,
    )
    assert summary["errors"] == []
    assert summary["synthesized"] == 1
    return (sources / "docs" / "doc-one.md").read_text(encoding="utf-8")


def test_document_page_without_recorded_conflict_shows_only_fixed_sentence(tmp_path: Path):
    """R1/R2: a synthesized document page ends in the fixed sentence, with no '(internal)' notes or self-contradiction section."""
    page = _synth_doc(tmp_path, "## Summary\n\nDoc says A, then not-A.\n\n## Connections\n\n- [[X]]\n")
    assert page.endswith(f"## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n")
    assert "(internal)" not in page
    assert page.lower().count("## contradictions") == 1


def test_document_page_keeps_recorded_conflict_with_both_claims(tmp_path: Path):
    """R1: a recorded conflict on a document page stays verbatim and the fixed sentence is not added."""
    conflict = "- Doc says A; [[Other]] says B."
    page = _synth_doc(tmp_path, f"## Summary\n\nS.\n\n## Contradictions\n\n{conflict}\n")
    assert conflict in page
    assert NOT_CHECKED_SENTENCE not in page


def _page(name: str, contradictions: str | None) -> str:
    tail = "" if contradictions is None else f"\n## Contradictions\n\n{contradictions}\n"
    return (
        f'---\ntitle: "{name}"\ntype: source\ntags: [docs]\ndate: 2026-04-09\n'
        f"source_file: raw/docs/{name}.md\nproject: docs\n---\n\n"
        f"## Summary\n\nReal synthesis of {name}.\n{tail}\n## Connections\n\n- [[{name}]]\n"
    )


def _lint(vault: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> tuple[int, str]:
    args = build_parser().parse_args(
        ["lint", "--vault", str(vault), "--rules", "contradiction_detection", *flags]
    )
    code = args.func(args)
    return code, capsys.readouterr().out


def _vault(tmp_path: Path, pages: dict[str, str | None]) -> Path:
    sources = tmp_path / "wiki" / "sources"
    sources.mkdir(parents=True)
    for name, body in pages.items():
        (sources / f"{name}.md").write_text(_page(name, body), encoding="utf-8")
    return tmp_path


def test_strict_lint_succeeds_and_lists_only_pages_needing_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """R3: strict lint exits 0 on a mixed vault, listing recorded-conflict and missing-section pages but not the fixed-sentence page."""
    vault = _vault(tmp_path, {
        "conflict-page": "- A says X; [[other-page]] says Y.",
        "missing-page": None,
        "quiet-page": NOT_CHECKED_SENTENCE,
    })
    code, out = _lint(vault, capsys, "--fail-on-errors", "--fail-on-warnings")
    assert code == 0
    assert "conflict-page" in out
    assert "missing-page" in out
    assert "quiet-page" not in out


def test_strict_lint_of_all_quiet_vault_reports_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """R3 negative: pages holding only the fixed sentence produce no contradiction finding at all."""
    vault = _vault(tmp_path, {"quiet-page": NOT_CHECKED_SENTENCE})
    code, out = _lint(vault, capsys, "--fail-on-errors", "--fail-on-warnings")
    assert code == 0
    assert "quiet-page" not in out
    assert "Contradictions" not in out


def test_v240_vault_yields_no_warning_or_error_without_migration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """R4: v2.4.0 filler wordings and missing sections surface only as info and leave pages untouched."""
    vault = _vault(tmp_path, {
        "filler-a": "None identified.",
        "filler-b": "No contradictions found with existing wiki content.",
        "no-section": None,
    })
    before = {p: p.read_text(encoding="utf-8") for p in (vault / "wiki" / "sources").glob("*.md")}
    code, out = _lint(vault, capsys, "--fail-on-errors", "--fail-on-warnings")
    assert code == 0
    assert "0 errors, 0 warnings" in out
    assert {p: p.read_text(encoding="utf-8") for p in before} == before


_GUIDANCE = [
    "llmwiki/agent_kit/commands/wiki-lint.md",
    "llmwiki/agent_kit/commands/wiki-ingest.md",
    "llmwiki/agent_kit/skills/llmwiki-ingest/SKILL.md",
    "docs/reference/cli.md",
    "CLAUDE.md",
    "AGENTS.md",
]


@pytest.mark.parametrize("rel", _GUIDANCE)
def test_guidance_states_the_exact_fixed_sentence(rel: str):
    """R5: every shipped guidance surface quotes the fixed sentence exactly, matching what synth writes."""
    assert NOT_CHECKED_SENTENCE in (REPO_ROOT / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("rel", [
    "llmwiki/agent_kit/commands/wiki-lint.md", "docs/reference/cli.md", "CLAUDE.md", "AGENTS.md",
])
def test_lint_guidance_describes_contradictions_as_info_only(rel: str):
    """R5: lint guidance calls the contradiction check info-only and never a filler detector."""
    lines = [
        line.lower() for line in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        if "contradictions" in line.lower() and NOT_CHECKED_SENTENCE.lower() in line.lower()
    ]
    assert any("info" in line for line in lines)
    assert not any("filler" in line for line in lines)
