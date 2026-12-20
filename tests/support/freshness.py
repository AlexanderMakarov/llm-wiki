"""Relative dates for full-lint fixtures that must stay inside content_freshness."""

from __future__ import annotations

from datetime import date, timedelta


def fresh_last_updated() -> str:
    """ISO date recent enough that content_freshness (90d) stays quiet."""
    return (date.today() - timedelta(days=7)).isoformat()
