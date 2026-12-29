"""Weekly tokens chart as rendered by a browser: column alignment and themes.

# @layer: e2e
# @spec: 468-weekly-tokens-per-agent
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from playwright.sync_api import Page

from llmwiki import build as build_mod
from llmwiki.session_tokens_usage import upsert_session_tokens
from tests.e2e.conftest import _seed_raw

# Old, middle, and current week, so a drift that grows along the axis shows.
_TODAY = datetime.now(UTC).date()
_DAYS = [_TODAY - timedelta(weeks=weeks) for weeks in (70, 35, 0)]


@pytest.fixture(scope="module")
def token_site_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    """`file://` prefix of a site whose usage file holds two agents' tokens."""
    workspace = tmp_path_factory.mktemp("weekly_tokens_e2e")
    raw = workspace / "raw"
    _seed_raw(raw / "sessions")
    for day in _DAYS:
        for agent, amount in (("claude_code", 3000), ("codex_cli", 1000)):
            upsert_session_tokens(
                workspace,
                session_key=f"{agent}-{day}",
                agent=agent,
                totals={"input": amount, "output": 0, "cache_read": 0, "cache_creation": 0},
                fingerprint=f"fp-{agent}-{day}",
                last_activity=f"{day}T12:00:00Z",
            )
    out = workspace / "site"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(build_mod, "RAW_DIR", raw)
        patch.setattr(build_mod, "RAW_SESSIONS", raw / "sessions")
        assert build_mod.build_site(out_dir=out, synthesize=False, wiki_dir=workspace / "wiki") == 0
    return out.as_uri()


def _column_boxes(page: Page, day: date) -> tuple[list[float], list[float]]:
    """(left, width) on screen of the heatmap cell and the weekly bar of ``day``."""
    sunday = day - timedelta(days=(day.weekday() + 1) % 7)
    boxes = []
    for selector, title in (
        (".heatmap-svg rect", f"Agents Tokens {day} "),
        (".weekly-tokens-svg .week-hit", f"Agents Tokens weekly {sunday} to "),
    ):
        box = page.locator(selector).filter(
            has=page.locator("title", has_text=title)
        ).bounding_box()
        boxes.append([box["x"], box["width"]])
    return boxes[0], boxes[1]


@pytest.mark.parametrize("width", [1280, 375])
def test_weekly_bars_sit_under_their_heatmap_columns(  # @regression
    page: Page, token_site_url: str, width: int
) -> None:
    """Each weekly bar has the on-screen position and width of its heatmap week column."""
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{token_site_url}/analytics.html")
    for day in _DAYS:
        cell, bar = _column_boxes(page, day)
        assert bar == pytest.approx(cell, abs=0.5), day


def test_agent_colors_follow_the_theme_and_match_the_legend(  # @regression
    page: Page, token_site_url: str
) -> None:
    """In each theme the bars are painted in the legend's colors, one distinct color per agent."""
    page.goto(f"{token_site_url}/analytics.html")
    painted = {}
    for theme in ("light", "dark"):
        page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
        legend = page.eval_on_selector_all(
            ".weekly-tokens-swatch", "els => els.map(e => getComputedStyle(e).backgroundColor)"
        )
        # The bottom-up segment order of one week is the legend order.
        bars = page.eval_on_selector_all(
            ".week-segment", "els => els.slice(0, 2).map(e => getComputedStyle(e).fill)"
        )
        assert bars == legend
        assert len(set(bars)) == 2
        painted[theme] = bars
    assert painted["light"] != painted["dark"]
