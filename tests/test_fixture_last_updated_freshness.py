"""Contract tests for the ``fresh_last_updated()`` helper against the
``content_freshness`` lint rule (#432).

A wiki page dated with ``fresh_last_updated()`` (today − 7 d) must produce
zero freshness warnings. A page dated today − 100 d must produce exactly one
warning — proving the rule still fires and that the fresh-date contract is
meaningful.

# @layer: unit
# @spec: 432-fixture-last-updated-freshness
# @regression
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from llmwiki.lint import load_pages, rules, run_lint  # noqa: F401 — force rule registration
from tests.support.freshness import fresh_last_updated


def _write_page(wiki: Path, name: str, last_updated: str) -> None:
    """Write a minimal entity page with the given ``last_updated`` date."""
    path = wiki / "entities" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'---\ntitle: "{name}"\ntype: entity\ntags: []\nsources: []\n'
        f"last_updated: {last_updated}\n---\n\n# {name}\n\nBody.\n",
        encoding="utf-8",
    )


def test_fresh_last_updated_produces_no_freshness_warning(tmp_path: Path) -> None:
    """A page dated with fresh_last_updated() must not trigger content_freshness."""
    wiki = tmp_path / "wiki"
    _write_page(wiki, "Recent", fresh_last_updated())
    outcome = run_lint(load_pages(wiki), selected=["content_freshness"])
    freshness_issues = [i for i in outcome.issues if i["rule"] == "content_freshness"]
    assert freshness_issues == [], (
        f"fresh_last_updated() produced a stale warning: {freshness_issues}"
    )


def test_stale_page_does_trigger_freshness_warning(tmp_path: Path) -> None:
    """A page dated 100 days ago must produce exactly one content_freshness warning."""
    wiki = tmp_path / "wiki"
    stale_date = (date.today() - timedelta(days=100)).isoformat()
    _write_page(wiki, "Stale", stale_date)
    outcome = run_lint(load_pages(wiki), selected=["content_freshness"])
    freshness_issues = [i for i in outcome.issues if i["rule"] == "content_freshness"]
    assert len(freshness_issues) == 1, (
        f"expected one content_freshness warning for a 100-day-old page, "
        f"got {freshness_issues}"
    )
    assert "entities/Stale.md" in freshness_issues[0]["page"]
