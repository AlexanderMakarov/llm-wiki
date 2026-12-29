"""Tests for ``llmwiki.viz_weekly_tokens`` — weekly tokens stacked by agent.

# @layer: unit
# @spec: 468-weekly-tokens-per-agent
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pytest

from llmwiki.adapters import REGISTRY, discover_all
from llmwiki.render.css import CSS
from llmwiki.viz_heatmap import CELL_SIZE, render_heatmap, window_bounds
from llmwiki.viz_weekly_tokens import weekly_tokens_card

END = date(2026, 7, 29)  # Wednesday
SVG_NS = "{http://www.w3.org/2000/svg}"


def _days(rows: dict[str, dict[str, object]]) -> dict[str, object]:
    return {day: {a: {"sum": n} for a, n in agents.items()} for day, agents in rows.items()}


def _card(rows: dict[str, dict[str, object]], end: date = END) -> str:
    return weekly_tokens_card(_days(rows), end_date=end)


def _svg(markup: str) -> ET.Element:
    return ET.fromstring(re.search(r"<svg.*?</svg>", markup, re.DOTALL).group(0))


def _rects(svg: ET.Element, cls: str) -> list[ET.Element]:
    return [r for r in svg.iter(f"{SVG_NS}rect") if r.get("class") == cls]


def _segments(markup: str) -> dict[float, list[ET.Element]]:
    """Segments per column x, bottom first."""
    columns: dict[float, list[ET.Element]] = {}
    for rect in _rects(_svg(markup), "week-segment"):
        columns.setdefault(float(rect.get("x")), []).append(rect)
    for rects in columns.values():
        rects.sort(key=lambda r: -float(r.get("y")))
    return columns


def _agents(rects: list[ET.Element]) -> list[str]:
    return [r.get("data-agent") for r in rects]


def _bottom(rect: ET.Element) -> float:
    return float(rect.get("y")) + float(rect.get("height"))


def _tips(markup: str) -> list[str]:
    return [t.text for t in _svg(markup).iter(f"{SVG_NS}title")]


def _legend(markup: str) -> list[tuple[str, str]]:
    """(color, text) per legend entry."""
    return re.findall(
        r'<li><span [^>]*style="background: ([^"]+)"[^>]*></span>([^<]+)</li>', markup,
    )


def test_saturday_and_next_day_fall_in_neighboring_weeks():  # @regression
    """Tokens on a Saturday and on the Sunday after it are in two adjacent bars."""
    markup = _card({"2026-07-18": {"claude_code": 100}, "2026-07-19": {"claude_code": 100}})
    first, second = sorted(_segments(markup))
    heatmap_xs = sorted({float(r.get("x")) for r in _svg(render_heatmap({}, END)).iter(f"{SVG_NS}rect")})
    assert heatmap_xs.index(second) == heatmap_xs.index(first) + 1


def test_days_of_one_week_add_up_in_one_bar():
    """The Sunday and the Saturday of one week share a bar that holds their sum."""
    markup = _card({"2026-07-19": {"claude_code": 100}, "2026-07-25": {"claude_code": 200}})
    assert _tips(markup) == [
        "Agents Tokens weekly 2026-07-19 to 2026-07-25 — 300 tokens\nClaude Code: 300"
    ]


def test_every_week_column_matches_the_heatmap():  # @regression
    """Bars, hover areas, month labels, and outer width sit on the heatmap's grid."""
    start, _ = window_bounds(END)
    rows = {
        (start + timedelta(days=offset)).isoformat(): {"claude_code": 100}
        for offset in range(0, (END - start).days + 1, 7)
    }
    chart = _svg(_card(rows))
    heatmap = _svg(render_heatmap({}, END))
    heatmap_xs = sorted({r.get("x") for r in heatmap.iter(f"{SVG_NS}rect")}, key=float)
    for cls in ("week-segment", "week-hit"):
        assert [r.get("x") for r in _rects(chart, cls)] == heatmap_xs
        assert {r.get("width") for r in _rects(chart, cls)} == {str(CELL_SIZE)}
    assert chart.get("width") == heatmap.get("width")
    assert chart.get("viewBox").split()[:3] == heatmap.get("viewBox").split()[:3]

    def months(svg: ET.Element) -> list[tuple[str, str]]:
        return [
            (t.get("x"), t.text) for t in svg.iter(f"{SVG_NS}text")
            if t.get("x") != "0"
        ]

    assert months(chart) == months(heatmap) != []


def test_days_outside_the_window_are_ignored():  # @regression
    """A day before the first week or after the end date adds no tokens."""
    start, _ = window_bounds(END)
    markup = _card({
        (start - timedelta(days=1)).isoformat(): {"codex_cli": 500},
        start.isoformat(): {"claude_code": 100},
        END.isoformat(): {"claude_code": 100},
        (END + timedelta(days=1)).isoformat(): {"codex_cli": 500},
    })
    assert [text for _, text in _legend(markup)] == ["Claude Code 200"]
    assert len(_segments(markup)) == 2


def test_malformed_and_non_positive_rows_are_skipped():
    """Bad dates, bad rows, and non-positive amounts leave the valid tokens unchanged."""
    days = _days({
        "not-a-date": {"codex_cli": 500},
        "2026-07-20": {"claude_code": 100, "codex_cli": 0, "opencode": -5, "openclaw": "x"},
    })
    days["2026-07-20"]["cursor_cli"] = 7
    days["2026-07-21"] = None
    markup = weekly_tokens_card(days, end_date=END)
    assert [text for _, text in _legend(markup)] == ["Claude Code 100"]


def test_segment_heights_are_proportional_to_tokens():  # @regression
    """Bars scale linearly to the tallest week, and segments to their agent's share."""
    markup = _card({
        "2026-07-13": {"claude_code": 750, "codex_cli": 250},
        "2026-07-20": {"claude_code": 500},
    })
    svg = _svg(markup)
    plot = float(_rects(svg, "week-hit")[0].get("height"))
    tall, short = (rects for _, rects in sorted(_segments(markup).items()))
    # The gap comes out of the lower segment, so tops and bottoms mark the split.
    assert float(tall[1].get("height")) == pytest.approx(plot * 0.25, abs=0.02)
    assert _bottom(tall[0]) - _bottom(tall[1]) == pytest.approx(plot * 0.75, abs=0.02)
    assert float(short[0].get("height")) == pytest.approx(plot * 0.5, abs=0.02)


def test_tall_segments_are_separated_by_a_gap():
    """Two tall segments leave one pixel of card color between them."""
    markup = _card({"2026-07-20": {"claude_code": 500, "codex_cli": 500}})
    (lower, upper), = _segments(markup).values()
    assert float(lower.get("y")) - _bottom(upper) == pytest.approx(1, abs=0.02)


def test_largest_agent_is_at_the_bottom_of_every_week():  # @regression
    """The stack order follows window totals, also in a week that another agent leads."""
    markup = _card({
        "2026-07-13": {"claude_code": 100, "codex_cli": 900},
        "2026-07-20": {"claude_code": 5000, "codex_cli": 100},
    })
    assert [_agents(rects) for rects in _segments(markup).values()] == [
        ["claude_code", "codex_cli"], ["claude_code", "codex_cli"],
    ]


def test_equal_totals_are_ordered_by_agent_id():
    """Agents with the same total stack and list by agent id, whatever the file order."""
    markup = _card({"2026-07-20": {"opencode": 100, "codex_cli": 100}})
    (rects,) = _segments(markup).values()
    assert _agents(rects) == ["codex_cli", "opencode"]
    assert [text for _, text in _legend(markup)] == ["Codex CLI 100", "OpenCode 100"]


def test_tiny_amounts_stay_visible_inside_the_plot():
    """Tiny segments are at least 1px tall and the tallest stack still ends at the plot top."""
    tiny = ["codex_cli", "cursor_cli", "opencode", "openclaw"]
    markup = _card({"2026-07-20": {"claude_code": 10**9, **dict.fromkeys(tiny, 1)}})
    (rects,) = _segments(markup).values()
    (hit,) = _rects(_svg(markup), "week-hit")
    assert len(rects) == 5
    assert all(float(r.get("height")) >= 1 for r in rects)
    assert float(rects[-1].get("y")) == pytest.approx(float(hit.get("y")), abs=0.02)
    assert _bottom(rects[0]) == pytest.approx(_bottom(hit), abs=0.02)
    for below, above in zip(rects, rects[1:], strict=False):
        assert _bottom(above) <= float(below.get("y")) + 0.02


def test_tooltip_lists_agents_of_that_week_largest_first():  # @regression
    """The tooltip ranks by the week's own amounts and names only agents with tokens then."""
    markup = _card({
        "2026-07-13": {"claude_code": 9_000_000, "opencode": 5},
        "2026-07-20": {"claude_code": 434_567, "cursor_cli": 800_000},
    })
    assert _tips(markup)[1] == (
        "Agents Tokens weekly 2026-07-19 to 2026-07-25 — 1.2M tokens\n"
        "Cursor CLI: 800.0K\nClaude Code: 434.6K"
    )


def test_current_week_ends_at_the_build_date():
    """The tooltip of the unfinished week stops at the end date."""
    (tip,) = _tips(_card({"2026-07-27": {"claude_code": 100}}))
    assert tip.startswith("Agents Tokens weekly 2026-07-26 to 2026-07-29 — ")


def test_hover_area_is_on_top_of_its_week():
    """The hover area follows the segments, accepts the pointer, and holds the only tooltip."""
    svg = _svg(_card({"2026-07-20": {"claude_code": 100, "codex_cli": 100}}))
    rects = list(svg.iter(f"{SVG_NS}rect"))
    assert [r.get("class") for r in rects] == ["week-segment", "week-segment", "week-hit"]
    assert rects[-1].get("fill") == "transparent"
    assert [len(r) for r in rects] == [0, 0, 1]


def test_scale_label_shows_the_tallest_week():
    """The scale label is the compact total of the tallest week, not of the window."""
    svg = _svg(_card({
        "2026-07-13": {"claude_code": 1_000_000, "codex_cli": 500_000},
        "2026-07-20": {"claude_code": 700_000},
    }))
    assert [t.text for t in svg.iter(f"{SVG_NS}text") if t.get("class") == "week-scale"] == ["1.5M"]


def test_legend_lists_window_totals_largest_first():  # @regression
    """The legend names every agent with its compact window total, largest first."""
    markup = _card({
        "2026-07-13": {"codex_cli": 900, "claude_code": 1_000_000},
        "2026-07-20": {"codex_cli": 2_000_000, "claude_code": 200_000},
    })
    assert [text for _, text in _legend(markup)] == ["Codex CLI 2.0M", "Claude Code 1.2M"]


def test_agent_keeps_its_color_when_the_ranking_changes():  # @regression
    """A color belongs to the agent, and the legend uses the same color as the bars."""
    seen = []
    for claude, codex in ((900, 100), (100, 900)):
        markup = _card({"2026-07-20": {"claude_code": claude, "codex_cli": codex}})
        (rects,) = _segments(markup).values()
        fills = {r.get("data-agent"): r.get("style").removeprefix("fill: ") for r in rects}
        assert [color for color, _ in _legend(markup)] == [fills[a] for a in _agents(rects)]
        seen.append(fills)
    assert seen[0] == seen[1]
    assert seen[0]["claude_code"] != seen[0]["codex_cli"]


def test_every_built_in_agent_has_its_own_color_in_every_theme():  # @regression
    """Built-in session adapters never share a color, and each color has a value per theme."""
    discover_all()
    agents = [
        name for name, adapter in REGISTRY.items()
        if adapter.is_ai_session and adapter.__module__.startswith("llmwiki.adapters.")
    ] + ["some_new_agent"]
    assert "claude_code" in agents
    markup = _card({"2026-07-20": dict.fromkeys(agents, 100)})
    colors = {re.fullmatch(r"var\((--[\w-]+), (#\w{6})\)", c).groups() for c, _ in _legend(markup)}
    assert len(colors) == len(agents)
    assert len({fallback for _, fallback in colors}) == len(agents)
    for prop, fallback in colors:
        light, system_dark, dark = re.findall(rf"{prop}: (#\w{{6}});", CSS)
        assert light == fallback
        assert system_dark == dark != light


def test_unlisted_agents_share_the_muted_color_and_keep_their_names():
    """Agents outside the color table are muted but still named separately."""
    legend = _legend(_card({"2026-07-20": {"agent_one": 200, "agent_two": 100}}))
    assert [text for _, text in legend] == ["Agent One 200", "Agent Two 100"]
    assert {color for color, _ in legend} == {"var(--agent-other, #7b8494)"}


def test_agent_names_are_escaped():
    """Markup in an agent id from the data file is shown as text, never as elements."""
    markup = _card({"2026-07-20": {'"><script>x</script>': 100}})
    assert "<script" not in markup.lower()
    assert markup.lower().count("&lt;script&gt;") == 3


def test_window_without_tokens_shows_zero_line():
    """When all tokens are older than the window, the card has no bars and says 0 tokens."""
    markup = _card({"2020-01-01": {"claude_code": 100}})
    svg = _svg(markup)
    assert list(svg.iter(f"{SVG_NS}rect")) == []
    assert "0 tokens</p>" in markup
    assert _legend(markup) == []


def test_svg_has_an_accessible_name_with_the_date_range():
    """Screen readers get the chart name and its date range."""
    svg = _svg(_card({"2026-07-20": {"claude_code": 100}}))
    start, _ = window_bounds(END)
    assert svg.get("role") == "img"
    assert svg.get("aria-label") == f"Agents Tokens weekly, {start} to {END}"
