"""Weekly tokens per agent: a stacked-bar chart for Analytics → Activity.

Static SVG built from ``days[YYYY-MM-DD][agent].sum`` in
``usage/session-tokens.json``. Weeks, column positions, and outer width come
from :mod:`llmwiki.viz_heatmap`, so every bar sits under its heatmap column.
"""

from __future__ import annotations

import html
from collections import Counter
from collections.abc import Mapping
from datetime import date, timedelta

from llmwiki.format_numbers import format_tokens
from llmwiki.viz_heatmap import (
    CELL_SIZE,
    ROW_COUNT,
    TOP_PAD,
    WINDOW_LABEL,
    iter_agent_day_tokens,
    month_label_parts,
    week_column_count,
    week_column_x,
    week_grid_width,
    window_bounds,
)
from llmwiki.viz_tokens import agent_display_name

_LABEL = "Agents Tokens weekly"

# The scale label sits between the month labels and the plot.
_PLOT_TOP = TOP_PAD + 12
_PLOT_HEIGHT = 90
_BASELINE_Y = _PLOT_TOP + _PLOT_HEIGHT
_BOTTOM_PAD = 4

_MIN_SEGMENT = 1.0
_SEGMENT_GAP = 1.0
# Shorter segments are drawn without a gap, so they stay visible.
_MIN_HEIGHT_FOR_GAP = 3.0

# Agent id → (CSS custom property, light-theme fallback). The page CSS holds
# the theme values.
_AGENT_COLORS: dict[str, tuple[str, str]] = {
    "claude_code": ("--agent-claude-code", "#257de0"),
    "codex_cli": ("--agent-codex-cli", "#e0561a"),
    "cursor_cli": ("--agent-cursor-cli", "#009a7d"),
    "cursor_ide": ("--agent-cursor-ide", "#b07c00"),
    "gemini_cli": ("--agent-gemini-cli", "#e0609a"),
    "opencode": ("--agent-opencode", "#008a17"),
    "openclaw": ("--agent-openclaw", "#6a4ce2"),
    "copilot_chat": ("--agent-copilot-chat", "#ec4647"),
}
_OTHER_COLOR = ("--agent-other", "#7b8494")


def _agent_color(agent: str) -> str:
    """CSS color value for an agent id."""
    prop, fallback = _AGENT_COLORS.get(agent, _OTHER_COLOR)
    return f"var({prop}, {fallback})"


def _largest_first(tokens: Mapping[str, int]) -> list[tuple[str, int]]:
    """Agents with their tokens, largest first, ties by agent id."""
    return sorted(tokens.items(), key=lambda item: (-item[1], item[0]))


def _tokens_by_week(
    days: Mapping[str, object] | None, start: date, end: date,
) -> list[Counter[str]]:
    """One ``{agent: tokens}`` mapping per week column of ``start..end``."""
    weeks: list[Counter[str]] = [Counter() for _ in range(week_column_count(start, end))]
    for day, agent, amount in iter_agent_day_tokens(days):
        if start <= day <= end:
            weeks[(day - start).days // ROW_COUNT][agent] += amount
    return weeks


def _segment_heights(tokens: list[int], tallest: int) -> list[float]:
    """Heights of one week's segments, in the order of ``tokens``.

    The stack is as tall as the week's share of ``tallest``. Segments below
    the minimum are raised to it, and the others share the remaining height.
    """
    minimum = min(_MIN_SEGMENT, _PLOT_HEIGHT / len(tokens))
    stack = max(sum(tokens) / tallest * _PLOT_HEIGHT, minimum * len(tokens))
    raised: set[int] = set()
    while True:
        rest = [i for i in range(len(tokens)) if i not in raised]
        rest_tokens = sum(tokens[i] for i in rest)
        rest_height = stack - minimum * len(raised)
        small = {i for i in rest if tokens[i] / rest_tokens * rest_height < minimum}
        if not small:
            break
        raised |= small
    return [
        minimum if i in raised else amount / rest_tokens * rest_height
        for i, amount in enumerate(tokens)
    ]


def _week_parts(
    week: Mapping[str, int], order: list[str], tallest: int, x: int, first: date, last: date,
) -> list[str]:
    """SVG parts of one non-empty week: segments, then the hover area."""
    agents = [agent for agent in order if agent in week]
    heights = _segment_heights([week[agent] for agent in agents], tallest)
    parts: list[str] = []
    bottom = float(_BASELINE_Y)
    for position, (agent, height) in enumerate(zip(agents, heights, strict=True), start=1):
        top = bottom - height
        has_gap = position < len(agents) and height >= _MIN_HEIGHT_FOR_GAP
        gap = _SEGMENT_GAP if has_gap else 0.0
        parts.append(
            f'<rect class="week-segment" data-agent="{html.escape(agent)}" '
            f'x="{x}" y="{top + gap:.2f}" width="{CELL_SIZE}" height="{height - gap:.2f}" '
            f'style="fill: {_agent_color(agent)}"/>'
        )
        bottom = top
    tip = "\n".join([
        f"{_LABEL} {first.isoformat()} to {last.isoformat()} — "
        f"{format_tokens(sum(week.values()))} tokens",
        *(
            f"{agent_display_name(agent)}: {format_tokens(amount)}"
            for agent, amount in _largest_first(week)
        ),
    ])
    parts.append(
        f'<rect class="week-hit" x="{x}" y="{_PLOT_TOP}" '
        f'width="{CELL_SIZE}" height="{_PLOT_HEIGHT}" fill="transparent">'
        f'<title>{html.escape(tip)}</title></rect>'
    )
    return parts


def _render_svg(weeks: list[Counter[str]], order: list[str], start: date, end: date) -> str:
    """The stacked-bar SVG, with ``order`` listing agents from the bottom up."""
    width = week_grid_width(len(weeks))
    height = _BASELINE_Y + _BOTTOM_PAD
    label = f"{_LABEL}, {start.isoformat()} to {end.isoformat()}"
    parts = [
        f'<svg class="weekly-tokens-svg" xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="{html.escape(label)}">',
        '<style>',
        '.weekly-tokens-svg text { font: 9px system-ui, -apple-system, sans-serif; '
        'fill: var(--text-muted, #64748b); }',
        '.weekly-tokens-svg line { stroke: var(--border, #d1d5db); stroke-width: 1; }',
        '</style>',
        *month_label_parts(start, end),
        f'<line x1="0" y1="{_BASELINE_Y}" x2="{width}" y2="{_BASELINE_Y}"/>',
    ]
    tallest = max(sum(week.values()) for week in weeks)
    if tallest:
        parts.append(f'<line x1="0" y1="{_PLOT_TOP}" x2="{width}" y2="{_PLOT_TOP}"/>')
        parts.append(
            f'<text class="week-scale" x="0" y="{_PLOT_TOP - 3}">{format_tokens(tallest)}</text>'
        )
    for col, week in enumerate(weeks):
        if not week:
            continue
        first = start + timedelta(days=col * ROW_COUNT)
        last = min(first + timedelta(days=ROW_COUNT - 1), end)
        parts.extend(_week_parts(week, order, tallest, week_column_x(col), first, last))
    parts.append('</svg>')
    return "\n".join(parts)


def _render_legend(ranked: list[tuple[str, int]]) -> str:
    """Agent colors, names, and totals, or a zero line without tokens."""
    if not ranked:
        return '<p class="heatmap-totals muted">0 tokens</p>'
    items = "".join(
        f'<li><span class="weekly-tokens-swatch" style="background: {_agent_color(agent)}" '
        f'aria-hidden="true"></span>'
        f'{html.escape(agent_display_name(agent))} {format_tokens(amount)}</li>'
        for agent, amount in ranked
    )
    return f'<ul class="weekly-tokens-legend">{items}</ul>'


def weekly_tokens_card(days: Mapping[str, object] | None, *, end_date: date) -> str:
    """Return the Activity card with weekly tokens stacked by agent.

    ``days`` is the ``days`` mapping of ``usage/session-tokens.json``. The
    chart covers the heatmap window that ends on ``end_date``.
    """
    start, end = window_bounds(end_date)
    weeks = _tokens_by_week(days, start, end)
    totals: Counter[str] = Counter()
    for week in weeks:
        totals.update(week)
    ranked = _largest_first(totals)
    svg = _render_svg(weeks, [agent for agent, _ in ranked], start, end)
    return (
        f'    <div class="activity-heatmap">\n'
        f'      <div class="heatmap-label muted">{_LABEL} · {WINDOW_LABEL}</div>\n'
        f'      {svg}\n'
        f'      {_render_legend(ranked)}\n'
        f'    </div>'
    )
