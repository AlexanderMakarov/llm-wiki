"""A number-shaped session project keeps its exact text.

A cwd whose last folder is non-ASCII slugifies to something like ``-2025``,
and the converter writes it unquoted as ``project: -2025``. The frontmatter
reader must keep that as text: the project names the folder its source pages
are filed under, and synth sorts every touched project name for the log, so a
number there failed the page write and then the whole run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from llmwiki._frontmatter import parse_frontmatter
from llmwiki.convert import flat_output_name, session_title
from llmwiki.synth.base import DummySynthesizer
from llmwiki.synth.pipeline import synthesize_new_sessions

_STARTED = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)
_DATE = "2026-07-01"

_RAW = """---
title: "{title}"
type: source
date: {date}
slug: {slug}
project: {project}
---

# Session

Synthetic transcript body.
"""


def _raw_text(slug: str, project: str) -> str:
    return _RAW.format(
        title=session_title(slug, _DATE), date=_DATE, slug=slug, project=project
    )


@pytest.mark.parametrize("project", ["-2025", "2025", "0123", "12e4", "true"])
def test_number_shaped_project_keeps_its_text(project: str) -> None:
    meta, _body = parse_frontmatter(_raw_text("brave-otter", project))

    assert meta["project"] == project


def test_synth_files_numeric_and_text_projects_in_one_run(tmp_path: Path) -> None:
    sessions = tmp_path / "raw" / "sessions"
    sessions.mkdir(parents=True)
    for slug, project in (("12345678", "-2025"), ("brave-otter", "demo-proj")):
        (sessions / flat_output_name(_STARTED, project, slug)).write_text(
            _raw_text(slug, project), encoding="utf-8"
        )
    sources = tmp_path / "wiki" / "sources"
    sources.mkdir(parents=True)

    summary = synthesize_new_sessions(
        backend=DummySynthesizer(),
        raw_dir=sessions,
        docs_dir=tmp_path / "raw" / "docs",
        wiki_sources_dir=sources,
        log_path=tmp_path / "wiki" / "log.md",
        state_file=tmp_path / "state.json",
        include_subagents="all",
        exclude_headless=False,
    )

    assert summary["synthesized"] == 2
    assert [p.name for p in (sources / "-2025").iterdir()] == [f"{_DATE}-12345678.md"]
    assert [p.name for p in (sources / "demo-proj").iterdir()] == [f"{_DATE}-brave-otter.md"]
