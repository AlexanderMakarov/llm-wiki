"""Tests for the auto-ingest synthesis pipeline (v0.5 · #36).

# @spec: 417-synth-tests-consolidate
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llmwiki._frontmatter import parse_frontmatter
from llmwiki.contradictions import NOT_CHECKED_SENTENCE, classify_contradictions
from llmwiki.source_topics import parse_source_topics, source_page_needs_topics_rewrite
from llmwiki.synth.base import BaseSynthesizer, DummySynthesizer
from llmwiki.synth.pipeline import (
    _build_source_page,
    _derive_baseline_tags,
    _discover_raw_sessions,
    _format_producer_breakdown,
    _load_prompt_template,
    _normalise_slug,
    _rebuild_index,
    _save_state,
    raw_source_key,
    synth_page_filename,
    synthesize_new_sessions,
)
from llmwiki.synth.stitch import stitch_chunk_bodies


def test_format_producer_breakdown_agents_then_docs():
    # agents ordered by count desc, docs last, singular/plural on docs
    assert _format_producer_breakdown({"Claude": 2, "Cursor": 1, "docs": 3}) == "2 Claude · 1 Cursor · 3 docs"
    assert _format_producer_breakdown({"docs": 1}) == "1 doc"
    assert _format_producer_breakdown({"Claude": 1}) == "1 Claude"
    assert _format_producer_breakdown({}) == ""            # empty → caller falls back to a count


# ─── fixtures ────────────────────────────────────────────────────────────


DEMO_SESSION = """---
title: "Session: test-synth — 2026-04-09"
type: source
tags: [claude-code, session-transcript]
date: 2026-04-09
source_file: raw/sessions/test-proj/2026-04-09-test-synth.md
slug: test-synth
project: test-proj
model: claude-sonnet-4-6
user_messages: 3
tool_calls: 5
---

# Session: test-synth — 2026-04-09

## Summary

Built a test fixture for the synthesis pipeline.

## Conversation

### Turn 1 — User

Write a test.

### Turn 1 — Assistant

Done. Used [[pytest]] and [[FastAPI]].
"""


class RealSynthesizer(BaseSynthesizer):
    """Backend whose output is a real page body — not a stub.

    The dummy backend's canned body counts as backlog (#24), so a corpus
    synthesized with it never reaches a steady state. Idempotency is a
    property of real synthesis output, which this backend stands in for.
    """

    name = "real"

    def is_available(self) -> bool:
        return True

    def synthesize_source_page(self, body, meta, prompt_template, **_kwargs):
        return (
            "## Summary\n\nReal synthesis.\n\n"
            "## Connections\n\n"
            "- [[pytest]] (entity) — test runner\n"
            "  - fact: Used in the session.\n"
        )


def _seed_raw(tmp_path: Path) -> Path:
    raw = tmp_path / "raw" / "sessions" / "test-proj"
    raw.mkdir(parents=True)
    (raw / "2026-04-09-test-synth.md").write_text(DEMO_SESSION, encoding="utf-8")
    return tmp_path / "raw" / "sessions"


# ─── DummySynthesizer ────────────────────────────────────────────────────


def test_dummy_synthesizer_is_always_available():
    assert DummySynthesizer().is_available() is True


def test_dummy_synthesizer_produces_valid_markdown():
    backend = DummySynthesizer()
    meta = {"slug": "test", "project": "demo", "date": "2026-04-09",
            "model": "claude-sonnet-4-6", "user_messages": 3, "tool_calls": 5}
    body = "# Test session\n\nSome content with [[pytest]] and [[FastAPI]].\n"
    result = backend.synthesize_source_page(body, meta, "template")
    assert "## Summary" in result
    assert "## Key Claims" in result
    assert "## Connections" in result
    # G-12 (#298): body mentions are surfaced in `## Raw Mentions` as
    # plain text, not wikilinks. Only real entity pages (the project
    # entity) are linked. pytest/FastAPI are mentioned, not linked.
    assert "## Raw Mentions" in result
    assert "pytest" in result
    assert "FastAPI" in result
    # Assert no fabricated wikilinks — the ONLY wikilink should be the
    # project entity, which the ingest workflow guarantees exists.
    assert "[[pytest]]" not in result
    assert "[[FastAPI]]" not in result
    assert "- [[Demo]] (entity) — parent project" in result
    assert "  - fact: Session covered project `demo`." in result
    topics = parse_source_topics(result)
    assert len(topics) == 1
    assert topics[0].name == "Demo"
    assert topics[0].kind == "entity"
    assert topics[0].description == "parent project"
    assert topics[0].facts == ["Session covered project `demo`."]
    assert source_page_needs_topics_rewrite(result) is False


def test_dummy_synthesizer_handles_empty_body():
    backend = DummySynthesizer()
    result = backend.synthesize_source_page("", {"slug": "empty"}, "template")
    assert "## Summary" in result
    assert "## Raw Mentions" in result
    assert "(no mentions detected)" in result
    # Unknown project: placeholder only — no bare [[wikilink]] without kind.
    assert "[[" not in result
    assert "*(connections auto-extracted by a real synthesizer will appear here)*" in result
    assert source_page_needs_topics_rewrite(result) is False


# ─── prompt template loading ─────────────────────────────────────────────


def test_load_prompt_template_returns_string():
    template = _load_prompt_template()
    assert isinstance(template, str)
    assert "{body}" in template
    assert "{meta}" in template
    assert "## Summary" in template


# ─── _discover_raw_sessions ─────────────────────────────────────────────


def test_discover_raw_sessions_finds_md_files(tmp_path: Path):
    raw = _seed_raw(tmp_path)
    sessions = _discover_raw_sessions(raw)
    assert len(sessions) == 1
    path, meta, body = sessions[0]
    assert meta["slug"] == "test-synth"
    assert meta["project"] == "test-proj"


def test_discover_raw_sessions_skips_underscore_files(tmp_path: Path):
    raw = _seed_raw(tmp_path)
    (raw / "test-proj" / "_context.md").write_text("# context\n", encoding="utf-8")
    sessions = _discover_raw_sessions(raw)
    assert len(sessions) == 1  # only the real session, not _context.md


def test_discover_raw_sessions_empty_dir(tmp_path: Path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _discover_raw_sessions(empty) == []


def test_discover_raw_sessions_missing_dir(tmp_path: Path):
    assert _discover_raw_sessions(tmp_path / "nonexistent") == []


# ─── _build_source_page ─────────────────────────────────────────────────


def test_build_source_page_has_frontmatter():
    meta = {"slug": "test", "title": "Session: test", "project": "demo",
            "date": "2026-04-09", "model": "claude-sonnet-4-6",
            "tags": ["claude-code"], "source_file": "raw/sessions/demo/test.md"}
    page = _build_source_page(meta, "## Summary\n\nTest body.\n")
    assert page.startswith("---\n")
    assert "type: source" in page
    assert "project: demo" in page
    assert "## Summary" in page


_META = {"slug": "t", "project": "demo", "date": "2026-04-09", "source_file": "raw/sessions/t.md"}
_REAL = "- Contradicts [[Other]] on: the default port."


def _body(page: str) -> str:
    return parse_frontmatter(page)[1]


@pytest.mark.parametrize(
    ("synthesized", "expected_body"),
    [
        pytest.param(
            "## Summary\n\nS.\n",
            f"## Summary\n\nS.\n\n## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n",
            id="missing-appended-at-end",
        ),
        pytest.param(
            "## Summary\n\nS.\n\n## Contradictions\n\n## Connections\n\n- [[X]] (entity) — x\n",
            f"## Summary\n\nS.\n\n## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n\n"
            "## Connections\n\n- [[X]] (entity) — x\n",
            id="empty-filled-in-place",
        ),
        pytest.param(
            f"## Summary\n\nS.\n\n## Contradictions\n\n- {NOT_CHECKED_SENTENCE}\n{_REAL}\n",
            f"## Summary\n\nS.\n\n## Contradictions\n\n{_REAL}\n",
            id="sentence-dropped-beside-real-bullet",
        ),
        pytest.param(
            "## Summary\n\nS.\n\n## Contradictions\n\nNone identified.\n",
            "## Summary\n\nS.\n\n## Contradictions\n\nNone identified.\n",
            id="other-filler-kept-verbatim",
        ),
        pytest.param(
            f"## Summary\n\nS.\n\n## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n\n"
            f"* {NOT_CHECKED_SENTENCE}\n{NOT_CHECKED_SENTENCE}\n\n## Connections\n\n- [[X]] (entity) — x\n",
            f"## Summary\n\nS.\n\n## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n\n"
            "## Connections\n\n- [[X]] (entity) — x\n",
            id="repeated-sentence-kept-once",
        ),
        pytest.param(
            "## Summary\n\nS.\n\n##\tContradictions\n",
            f"## Summary\n\nS.\n\n##\tContradictions\n\n{NOT_CHECKED_SENTENCE}\n",
            id="tab-heading-filled-in-place",
        ),
        pytest.param(
            "## Summary\n\nS.\n\n## contradictions\n\n## Connections\n\n- [[X]] (entity) — x\n",
            f"## Summary\n\nS.\n\n## contradictions\n\n{NOT_CHECKED_SENTENCE}\n\n"
            "## Connections\n\n- [[X]] (entity) — x\n",
            id="lowercase-heading-filled-in-place",
        ),
        pytest.param(
            "## Summary\n\n```md\n## Contradictions\n```\n",
            "## Summary\n\n```md\n## Contradictions\n```\n\n"
            f"## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n",
            id="fenced-heading-is-content",
        ),
    ],
)
def test_build_source_page_guarantees_an_honest_contradictions_section(synthesized, expected_body):
    """Every built source page carries a Contradictions section; synth adds or removes only the fixed sentence."""
    body = _body(_build_source_page(_META, synthesized))
    assert body == expected_body
    if NOT_CHECKED_SENTENCE in body:
        assert classify_contradictions(body) == "ok"


def test_stitched_chunks_keep_only_the_recorded_conflict():
    """A multi-chunk page where one chunk recorded a conflict shows that conflict, not the fixed sentence too."""
    quiet = f"## Summary\n\nA.\n\n## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n"
    loud = f"## Summary\n\nB.\n\n## Contradictions\n\n{_REAL}\n"
    body = _body(_build_source_page(_META, stitch_chunk_bodies([quiet, loud])))
    assert NOT_CHECKED_SENTENCE not in body
    assert body.endswith(f"## Contradictions\n\n{_REAL}\n")
    assert classify_contradictions(body) == "review"


def test_stitched_chunks_with_only_the_sentence_keep_it_once():
    """Two quiet chunks, one with a list marker, stitch into a page that reads as not checked."""
    bare = f"## Summary\n\nA.\n\n## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n"
    bullet = f"## Summary\n\nB.\n\n## Contradictions\n\n- {NOT_CHECKED_SENTENCE}\n"
    body = _body(_build_source_page(_META, stitch_chunk_bodies([bare, bullet])))
    assert body.count(NOT_CHECKED_SENTENCE) == 1
    assert classify_contradictions(body) == "ok"


# ─── synthesize_new_sessions (full pipeline) ────────────────────────────


def test_synthesize_fresh_run_produces_source_pages(tmp_path: Path):
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    # Create log.md so _append_log doesn't fail
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=DummySynthesizer(),
        raw_dir=raw,
        wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert summary["total_scanned"] == 1
    assert summary["new_files"] == 1
    assert summary["synthesized"] == 1
    assert summary["errors"] == []
    # G-06 (#292): output filename is date-prefixed to prevent silent
    # slug collisions across sessions with identical haiku-style slugs.
    out_file = wiki_sources / "test-proj" / "2026-04-09-test-synth.md"
    assert out_file.exists(), f"expected date-prefixed file at {out_file}"
    content = out_file.read_text(encoding="utf-8")
    assert "type: source" in content
    assert "## Summary" in content
    # #27: the log entry carries a producer breakdown (the fixture session's
    # `model: claude-sonnet-4-6` classifies as Claude), not a bare count.
    log_text = log_file.read_text(encoding="utf-8")
    assert "- Processed: 1 Claude" in log_text


def test_synthesized_page_without_contradictions_gets_the_fixed_sentence(tmp_path: Path):
    """A written source page whose model output omitted Contradictions reads as not checked."""
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=RealSynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources, log_path=log_file,
    )

    assert summary["errors"] == []
    page = (wiki_sources / "test-proj" / "2026-04-09-test-synth.md").read_text(encoding="utf-8")
    assert page.endswith(f"## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n")
    assert classify_contradictions(page) == "ok"


def test_synthesize_idempotent_rerun_is_noop(tmp_path: Path):
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    # First run
    s1 = synthesize_new_sessions(
        backend=RealSynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert s1["synthesized"] == 1

    # Second run — should be a no-op (mtime hasn't changed)
    s2 = synthesize_new_sessions(
        backend=RealSynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert s2["new_files"] == 0
    assert s2["synthesized"] == 0


def test_stub_pages_stay_in_the_backlog(tmp_path: Path):
    """A dummy-backend page is filler — the source stays unsynthesized (#24)."""
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    common = dict(
        raw_dir=raw, wiki_sources_dir=wiki_sources, log_path=log_file,
    )
    assert synthesize_new_sessions(backend=DummySynthesizer(), **common)["synthesized"] == 1
    # Still pending: the dummy page carries no synthesis.
    s2 = synthesize_new_sessions(backend=DummySynthesizer(), **common)
    assert s2["new_files"] == 1
    # A real backend fills it, and only then does the source drop out.
    assert synthesize_new_sessions(backend=RealSynthesizer(), **common)["synthesized"] == 1
    assert synthesize_new_sessions(backend=RealSynthesizer(), **common)["new_files"] == 0


def test_synthesize_force_resynthesizes(tmp_path: Path):
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    # First run
    synthesize_new_sessions(
        backend=DummySynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    # Force re-run
    s2 = synthesize_new_sessions(
        backend=DummySynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        force=True, log_path=log_file,
    )
    assert s2["new_files"] == 1
    assert s2["synthesized"] == 1


def test_synthesize_skip_already_processed(tmp_path: Path):
    """After synthesizing once, a second run skips the same session."""
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    # First run — synthesizes
    s1 = synthesize_new_sessions(
        backend=RealSynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert s1["synthesized"] == 1

    # Second run — skips (already done, mtime unchanged)
    s2 = synthesize_new_sessions(
        backend=RealSynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert s2["new_files"] == 0
    assert s2["synthesized"] == 0


def test_connections_only_page_queued_for_topics_rewrite(tmp_path: Path):
    """Legacy Connections (``- [[Foo]] — why``) re-synthesizes despite current mtime (#147)."""
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    out = wiki_sources / "test-proj"
    out.mkdir(parents=True)
    page = out / "2026-04-09-test-synth.md"
    page.write_text(
        "---\n"
        'title: "Session: test-synth"\n'
        "type: source\n"
        "source_file: raw/sessions/test-proj/2026-04-09-test-synth.md\n"
        "project: test-proj\n"
        "---\n\n"
        "## Summary\n\nOld page.\n\n"
        "## Connections\n\n"
        "- [[Foo]] — why\n",
        encoding="utf-8",
    )
    assert source_page_needs_topics_rewrite(page.read_text(encoding="utf-8")) is True

    raw_file = raw / "test-proj" / "2026-04-09-test-synth.md"
    state_file = tmp_path / "llmwiki-state.json"
    _save_state({"test-proj/2026-04-09-test-synth.md": raw_file.stat().st_mtime}, state_file)

    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=RealSynthesizer(),
        raw_dir=raw,
        wiki_sources_dir=wiki_sources,
        log_path=log_file,
        state_file=state_file,
    )
    assert summary["new_files"] == 1
    assert summary["synthesized"] == 1
    rewritten = page.read_text(encoding="utf-8")
    assert source_page_needs_topics_rewrite(rewritten) is False
    assert "(entity)" in rewritten


def test_parseable_kind_page_skipped_when_mtime_current(tmp_path: Path):
    """A page with ``(entity)`` kinds is done — mtime-current re-run is a no-op (#147)."""
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    out = wiki_sources / "test-proj"
    out.mkdir(parents=True)
    page = out / "2026-04-09-test-synth.md"
    page.write_text(
        "---\n"
        'title: "Session: test-synth"\n'
        "type: source\n"
        "source_file: raw/sessions/test-proj/2026-04-09-test-synth.md\n"
        "project: test-proj\n"
        "---\n\n"
        "## Summary\n\nMigrated page.\n\n"
        "## Connections\n\n"
        "- [[Foo]] (entity) — why\n"
        "  - fact: Already shaped.\n",
        encoding="utf-8",
    )
    assert source_page_needs_topics_rewrite(page.read_text(encoding="utf-8")) is False

    raw_file = raw / "test-proj" / "2026-04-09-test-synth.md"
    state_file = tmp_path / "llmwiki-state.json"
    _save_state({"test-proj/2026-04-09-test-synth.md": raw_file.stat().st_mtime}, state_file)

    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=DummySynthesizer(),
        raw_dir=raw,
        wiki_sources_dir=wiki_sources,
        log_path=log_file,
        state_file=state_file,
    )
    assert summary["new_files"] == 0
    assert summary["synthesized"] == 0
    # Untouched — Dummy never ran.
    assert "- [[Foo]] (entity) — why" in page.read_text(encoding="utf-8")


def test_synthesize_unavailable_backend(tmp_path: Path):
    class BrokenBackend(BaseSynthesizer):
        def synthesize_source_page(self, *a, **k):
            raise RuntimeError("should not be called")
        def is_available(self):
            return False

    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)

    summary = synthesize_new_sessions(
        backend=BrokenBackend(), raw_dir=raw, wiki_sources_dir=wiki_sources,
    )
    assert "not available" in summary["errors"][0]
    assert summary["synthesized"] == 0


def test_synthesize_backend_error_is_graceful(tmp_path: Path):
    class CrashingBackend(BaseSynthesizer):
        def synthesize_source_page(self, *a, **k):
            raise ValueError("LLM exploded")
        def is_available(self):
            return True

    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=CrashingBackend(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert summary["synthesized"] == 0
    assert summary["skipped"] == 1
    assert "LLM exploded" in summary["errors"][0]


# ─── G-06 (#292): slug-collision prevention ─────────────────────────────


def test_synthesize_date_prefix_prevents_slug_collisions(tmp_path: Path):
    """Two sessions with the same slug but different dates must BOTH
    end up on disk — no silent overwrites."""
    raw = tmp_path / "raw" / "sessions" / "proj"
    raw.mkdir(parents=True)
    # Two sessions, same slug, different dates — this was the demo-corpus
    # failure mode where 777 synthesized collapsed to 714 on disk.
    for d in ("2026-03-01", "2026-04-01"):
        (raw / f"{d}-flickering-orbiting-fern.md").write_text(
            f"---\nslug: flickering-orbiting-fern\nproject: proj\n"
            f"date: {d}\nmodel: claude-sonnet-4-6\n---\n\n# body {d}\n",
            encoding="utf-8",
        )
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=DummySynthesizer(),
        raw_dir=tmp_path / "raw" / "sessions",
        wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert summary["synthesized"] == 2
    written = sorted((wiki_sources / "proj").glob("*.md"))
    assert len(written) == 2, f"expected 2 files, got {written}"
    # Both files must exist and be distinct
    names = {p.name for p in written}
    assert "2026-03-01-flickering-orbiting-fern.md" in names
    assert "2026-04-01-flickering-orbiting-fern.md" in names


# ─── G-21 (#307): slug normalisation ────────────────────────────────────


def test_slug_normalisation_strips_unsafe_chars():
    assert _normalise_slug("00 - Master Framework Index") == "00-Master-Framework-Index"
    assert _normalise_slug("path/with/slashes") == "unknown"
    assert _normalise_slug('bad:chars<here>|pipe"quote') == "bad-charsherepipe-quote"
    assert _normalise_slug("") == "unknown"
    assert _normalise_slug("   ") == "unknown"
    # Native scripts, Unicode Latin letters, and dashes are preserved.
    assert _normalise_slug("café-naïve") == "café-naïve"
    assert _normalise_slug("Հայկական թեմա") == "Հայկական-թեմա"


def test_synth_page_filename_bounds_date_prefixed_native_slug():
    filename = synth_page_filename(
        {"slug": "Հայ" * 100, "date": "2026-12-03"},
        "fallback",
    )
    assert filename.startswith("2026-12-03-Հայ")
    assert filename.endswith("Հայ")
    assert len(f"{filename}.md".encode()) <= 255


# ─── G-09 (#295): index rebuild ─────────────────────────────────────────


def test_synthesize_rebuilds_index_md(tmp_path: Path):
    """After synthesize, wiki/index.md must list every source page."""
    raw = _seed_raw(tmp_path)
    wiki_dir = tmp_path / "wiki"
    wiki_sources = wiki_dir / "sources"
    wiki_sources.mkdir(parents=True)
    entity = wiki_dir / "entities" / "Testperson.md"
    entity.parent.mkdir(parents=True)
    entity.write_text('---\ntitle: "Testperson"\n---\n\n# Testperson\n', encoding="utf-8")
    # Seed an index.md with hand-curated content that must survive.
    (wiki_dir / "index.md").write_text(
        "# Wiki Index\n\n## Overview\n- curated\n\n## Sources\n*(none)*\n"
        "\n## Entities\n- [Testperson](entities/Testperson.md) — keep me\n",
        encoding="utf-8",
    )
    log_file = wiki_dir / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    synthesize_new_sessions(
        backend=DummySynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )

    idx = (wiki_dir / "index.md").read_text(encoding="utf-8")
    # Source is listed
    assert "sources/test-proj/2026-04-09-test-synth.md" in idx
    # Hand-curated Entities entry survived, description included (#71)
    assert "[Testperson](entities/Testperson.md) — keep me" in idx
    # Overview line survived
    assert "- curated" in idx


def test_synthesize_drops_dead_index_entries(tmp_path: Path):
    """#71: an entry whose page is gone is a lint error nothing could fix.

    The rebuild that ran before #71 only rewrote `## Sources`, so a link to a
    deleted entity stayed in the catalog forever.
    """
    raw = _seed_raw(tmp_path)
    wiki_dir = tmp_path / "wiki"
    wiki_sources = wiki_dir / "sources"
    wiki_sources.mkdir(parents=True)
    (wiki_dir / "index.md").write_text(
        "# Wiki Index\n\n## Sources (0)\n\n"
        "## Entities (1)\n- [Deleted](entities/Deleted.md) — page is gone\n",
        encoding="utf-8",
    )
    log_file = wiki_dir / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    synthesize_new_sessions(
        backend=DummySynthesizer(), raw_dir=raw, wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )

    idx = (wiki_dir / "index.md").read_text(encoding="utf-8")
    assert "entities/Deleted.md" not in idx
    assert "## Entities (0)" in idx


def test_rebuild_index_creates_index_when_missing(tmp_path: Path):
    """If wiki/index.md doesn't exist yet, _rebuild_index seeds one."""
    wiki_dir = tmp_path / "wiki"
    sources = wiki_dir / "sources" / "proj"
    sources.mkdir(parents=True)
    (sources / "2026-04-09-hello.md").write_text(
        '---\ntitle: "Session: hello"\ntype: source\n---\n# body\n',
        encoding="utf-8",
    )
    out = _rebuild_index(wiki_dir)
    assert out is not None and out.is_file()
    text = out.read_text(encoding="utf-8")
    assert "## Sources" in text
    assert "sources/proj/2026-04-09-hello.md" in text


def test_rebuild_index_lists_projects(tmp_path: Path):
    """Project stubs under wiki/projects/ land in ## Projects."""
    wiki_dir = tmp_path / "wiki"
    sources = wiki_dir / "sources" / "proj"
    sources.mkdir(parents=True)
    (sources / "2026-04-09-hello.md").write_text(
        '---\ntitle: "Session: hello"\ntype: source\n---\n# body\n',
        encoding="utf-8",
    )
    projects = wiki_dir / "projects"
    projects.mkdir()
    (projects / "llm-wiki.md").write_text(
        "---\ntitle: llm-wiki\ntype: project\n---\n# llm-wiki\n",
        encoding="utf-8",
    )
    (wiki_dir / "index.md").write_text(
        "# Wiki Index\n\n## Sources\n*(none)*\n\n## Entities\n- keep me\n",
        encoding="utf-8",
    )
    _rebuild_index(wiki_dir)
    text = (wiki_dir / "index.md").read_text(encoding="utf-8")
    assert "## Projects" in text
    assert "projects/llm-wiki.md" in text
    assert "## Entities" in text and "- keep me" in text


# ─── G-20 (#306): batched log entry ─────────────────────────────────────


def test_synthesize_logs_one_summary_entry_per_run(tmp_path: Path):
    """Each synthesize invocation should append ONE log heading total,
    not one per page (old behaviour produced 60+ lines per run)."""
    raw = tmp_path / "raw" / "sessions" / "proj"
    raw.mkdir(parents=True)
    for i in range(3):
        (raw / f"2026-04-{i + 1:02d}-slug-{i}.md").write_text(
            f"---\nslug: slug-{i}\nproject: proj\ndate: 2026-04-{i + 1:02d}\n---\n"
            f"# body {i}\n",
            encoding="utf-8",
        )
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    log_file = tmp_path / "wiki" / "log.md"
    log_file.write_text("# Log\n", encoding="utf-8")

    summary = synthesize_new_sessions(
        backend=DummySynthesizer(),
        raw_dir=tmp_path / "raw" / "sessions",
        wiki_sources_dir=wiki_sources,
        log_path=log_file,
    )
    assert summary["synthesized"] == 3
    log_text = log_file.read_text(encoding="utf-8")
    synth_headings = [
        ln for ln in log_text.splitlines()
        if ln.startswith("## [") and "synthesize" in ln
    ]
    assert len(synth_headings) == 1, (
        f"expected one batched synth entry, got {len(synth_headings)}:\n"
        + "\n".join(synth_headings)
    )
    # Separator check: G-08 (#294) uses "→" arrow, not raw slash
    assert "sessions across" in synth_headings[0]


# ─── #147 job 1: prepare_known_names once per synth run ─────────────────


class _CountingDummy(DummySynthesizer):
    """Counts synthesize_source_page calls (Dummy is_llm=False → no job 1)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def synthesize_source_page(self, body, meta, prompt_template, **_kwargs):
        self.calls.append(str(meta.get("slug", "")))
        return super().synthesize_source_page(body, meta, prompt_template)


class _Job1Backend(BaseSynthesizer):
    """is_llm backend that records call order; job 1 returns consolidation JSON."""

    name = "job1-spy"
    is_llm = True

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.prompts: list[str] = []

    def is_available(self) -> bool:
        return True

    def synthesize_source_page(self, body, meta, prompt_template, **_kwargs):
        slug = str(meta.get("slug", ""))
        self.calls.append(slug)
        self.prompts.append(prompt_template)
        if slug == "known-names":
            return (
                '{"topics": [{"canonical": "SharedTopic", "kind": "concept",'
                ' "description": "A shared scope.", "aliases": []}],'
                ' "dropped": []}'
            )
        return (
            "## Summary\n\nReal synthesis.\n\n"
            "## Connections\n\n- [[SharedTopic]] (concept) — shared\n"
        )


def _seed_existing_topic_sources(wiki_sources: Path) -> None:
    """Two existing source pages linking the same name → min_sessions=2."""
    proj = wiki_sources / "proj"
    proj.mkdir(parents=True)
    for stem in ("prior-a", "prior-b"):
        (proj / f"{stem}.md").write_text(
            f"---\ntitle: {stem}\nproject: proj\n"
            f"source_file: raw/sessions/2026-01-01T00-00-proj-{stem}.md\n"
            f"---\n\n## Summary\n[[SharedTopic]]\n",
            encoding="utf-8",
        )


def test_dummy_synth_does_not_call_job1_prepare_known_names(tmp_path: Path):
    raw = _seed_raw(tmp_path)
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    _seed_existing_topic_sources(wiki_sources)
    backend = _CountingDummy()
    summary = synthesize_new_sessions(
        backend=backend,
        raw_dir=raw,
        wiki_sources_dir=wiki_sources,
        state_file=tmp_path / "state.json",
        log_path=tmp_path / "wiki" / "log.md",
    )
    assert summary["synthesized"] == 1
    assert "known-names" not in backend.calls
    assert len(backend.calls) == 1


def test_llm_synth_runs_prepare_known_names_once_before_pages(tmp_path: Path):
    raw = tmp_path / "raw" / "sessions" / "test-proj"
    raw.mkdir(parents=True)
    for i, stem in enumerate(("new-a", "new-b")):
        (raw / f"2026-04-1{i}-test-{stem}.md").write_text(
            f"---\nslug: {stem}\nproject: test-proj\ndate: 2026-04-1{i}\n---\n"
            f"# {stem}\n[[SharedTopic]]\n",
            encoding="utf-8",
        )
    wiki_sources = tmp_path / "wiki" / "sources"
    wiki_sources.mkdir(parents=True)
    _seed_existing_topic_sources(wiki_sources)
    backend = _Job1Backend()
    summary = synthesize_new_sessions(
        backend=backend,
        raw_dir=tmp_path / "raw" / "sessions",
        wiki_sources_dir=wiki_sources,
        state_file=tmp_path / "state.json",
        log_path=tmp_path / "wiki" / "log.md",
        concurrency=1,
    )
    assert summary["synthesized"] == 2, summary["errors"]
    assert backend.calls[0] == "known-names"
    assert backend.calls.count("known-names") == 1
    assert set(backend.calls[1:]) == {"new-a", "new-b"}
    # Job 2 pages share one byte-identical vocabulary prefix.
    assert len(backend.prompts) == 3
    page_prompts = backend.prompts[1:]
    assert page_prompts[0] == page_prompts[1]
    assert "SharedTopic" in page_prompts[0]
    assert (tmp_path / ".llmwiki-topics.json").is_file()


# ─── Baseline tags guarantee (#271 follow-up) ───────────────────────────


def test_derive_baseline_tags_preserves_existing():
    tags = _derive_baseline_tags({
        "tags": ["claude-code", "session-transcript"],
        "project": "demo", "model": "claude-sonnet-4-6",
    })
    assert "claude-code" in tags
    assert "session-transcript" in tags


def test_derive_baseline_tags_adds_project_slug():
    tags = _derive_baseline_tags({
        "tags": [], "project": "my-project", "model": "",
    })
    assert "my-project" in tags


def test_derive_baseline_tags_adds_session_transcript_marker():
    tags = _derive_baseline_tags({"tags": [], "project": "", "model": ""})
    assert "session-transcript" in tags
    assert len(tags) >= 1  # never empty


def test_derive_baseline_tags_collapses_model_to_family():
    tags = _derive_baseline_tags({
        "tags": [], "project": "", "model": "claude-sonnet-4-6",
    })
    assert "claude" in tags


def test_derive_baseline_tags_deduplicates():
    tags = _derive_baseline_tags({
        "tags": ["claude-code", "demo"],
        "project": "demo", "model": "claude-sonnet-4-6",
    })
    # `demo` already present as a raw tag — project shouldn't duplicate it.
    assert tags.count("demo") == 1


def test_derive_baseline_tags_skips_unknown_project():
    tags = _derive_baseline_tags({"tags": [], "project": "unknown", "model": ""})
    assert "unknown" not in tags


def test_build_source_page_always_has_non_empty_tags():
    """#271 follow-up: the synthesize pipeline must never emit a page
    with empty `tags: []` — that was tripping the new
    tags_topics_convention lint rule."""
    # Completely bare metadata — worst case.
    page = _build_source_page({}, "body")
    # Frontmatter should have a tag list with at least one entry.
    fm_line = [ln for ln in page.splitlines() if ln.startswith("tags:")][0]
    assert "tags: []" not in fm_line, "synth pages must never have empty tags"


# ─── A document is not a transcript (#307) ──────────────────────────────
# @layer: unit
# @spec: 307-doc-source-provenance
# @regression


@pytest.mark.parametrize(
    ("raw_tags", "present", "absent"),
    [
        # Hand-placed doc with no frontmatter at all: the doc stamp is what
        # keeps the list non-empty, so it must not be the session one.
        ([], ["raw-doc"], ["session-transcript"]),
        # The stamp `llmwiki add` / wiki_add normally ships is kept as-is.
        (["raw-doc"], ["raw-doc"], ["session-transcript"]),
        # `wiki-add` alone already classifies the source — no second stamp.
        (["wiki-add"], ["wiki-add"], ["session-transcript", "raw-doc"]),
    ],
)
def test_derive_baseline_tags_never_stamps_a_doc_as_a_transcript(
    raw_tags: list[str], present: list[str], absent: list[str]
):
    """A ``raw/docs/`` source keeps one non-empty doc stamp and never reads as a session in tag filters (#307)."""
    tags = _derive_baseline_tags(
        {"tags": list(raw_tags), "project": "docs", "model": ""}, is_doc=True
    )
    assert tags, "baseline tags must never be empty, doc or session"
    for tag in present:
        assert tag in tags
    for tag in absent:
        assert tag not in tags


def test_build_source_page_threads_is_doc_into_frontmatter_tags():
    """``_build_source_page(is_doc=True)`` must write the doc stamp into frontmatter instead of the session one (#307)."""
    page = _build_source_page(
        {"slug": "openclaw", "project": "docs"}, "## Summary\n\nbody\n", is_doc=True
    )
    meta, _body = parse_frontmatter(page)
    assert "raw-doc" in meta["tags"]
    assert "session-transcript" not in meta["tags"]


@pytest.mark.parametrize(
    ("rel", "is_doc", "expected"),
    [
        ("docs::openclaw.md", True, "raw/docs/openclaw.md"),
        ("docs::openclaw/openclaw.md", True, "raw/docs/openclaw/openclaw.md"),
        # Windows separators: the claim is read back as a vault-relative URL.
        ("docs::openclaw\\openclaw.md", True, "raw/docs/openclaw/openclaw.md"),
        ("proj/2026-04-09-sess.md", False, "raw/sessions/proj/2026-04-09-sess.md"),
    ],
)
def test_raw_source_key_names_the_raw_file_an_item_stands_for(
    rel: str, is_doc: bool, expected: str
):
    """A synth-state rel resolves to the vault-relative ``raw/`` path a page claims as ``source_file`` (#307)."""
    assert raw_source_key(rel, is_doc=is_doc) == expected
