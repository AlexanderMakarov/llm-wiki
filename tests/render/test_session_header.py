"""Session page header line when the agent's store lacks a field.

# @layer: unit
# @spec: 475-gemini-cli-support
# @regression
"""
from __future__ import annotations

from pathlib import Path

from llmwiki.build import render_session

HEADER = "**Project:** `demo` · **Branch:** `` · **Mode:** `` · **Model:** ``"


def _page(body: str, tmp_path: Path) -> str:
    meta = {"title": "Session: abc", "slug": "abc", "project": "demo", "date": "2026-01-05"}
    return render_session(Path("raw/sessions/abc.md"), meta, body, tmp_path, "demo").read_text(encoding="utf-8")


def test_stored_page_with_empty_fields_keeps_every_label(tmp_path: Path) -> None:
    html = _page(f"# Session\n\n{HEADER}\n\n## Conversation\n", tmp_path)
    for label in ("Branch", "Mode", "Model"):
        assert f"<strong>{label}:</strong> not recorded" in html


def test_only_the_header_line_is_changed(tmp_path: Path) -> None:
    html = _page(f"{HEADER}\n\n## Conversation\n\n```\n{HEADER}\n```\n", tmp_path)
    assert html.count("</strong> not recorded") == 3
    assert "**Branch:** ``" in html
