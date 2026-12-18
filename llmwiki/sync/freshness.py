"""Per-agent import freshness (#422).

``convert_all`` stores one record per adapter under ``sync.adapters``
(``last_checked``, ``last_import``, ``newest_source``, ``candidates``,
``failed``). This module turns a record into a verdict for
``sync --status`` and counts sources waiting for the next sync.

Spec: ``context/spec/419-agent-import-freshness/``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from llmwiki.convert import discover_lookback_refs
from llmwiki.state_store import mtime_from_state
from llmwiki.sync.lookback import resolve_effective_since


@dataclass(frozen=True)
class AdapterFreshness:
    """One agent's import freshness as ``sync --status`` reports it.

    ``verdict`` is ``error`` (the last sync could not list the store),
    ``stale`` / ``pending`` / ``never`` / ``ok``, or ``unknown`` when the
    pending count could not be computed now. ``pending``
    is ``None`` when unknown; ``lag_seconds`` is ``None`` when there is no
    positive lag to report.
    """

    name: str
    verdict: str
    last_import: datetime | None
    newest_source: datetime | None
    pending: int | None
    failed: int
    lag_seconds: float | None


def parse_iso(value: Any) -> datetime | None:
    """Parse a stored ``YYYY-MM-DDTHH:MM:SSZ`` string; ``None`` when absent or malformed."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def classify(
    name: str,
    record: Mapping[str, Any] | None,
    *,
    pending: int | None,
    now: datetime | None = None,
) -> AdapterFreshness:
    """Classify one adapter's stored record plus a live ``pending`` count.

    ``error`` when the last sync could not list the store; else ``stale``
    when it had failures; else ``unknown`` when
    ``pending`` is ``None``; else ``pending`` when sources wait; else
    ``never`` without a ``last_import``; else ``ok``. Lag is
    ``newest_source - last_import`` for stale/pending agents, or the
    newest source's age when the agent never imported.
    """
    record = record if isinstance(record, Mapping) else {}
    now = now or datetime.now(UTC)
    try:
        failed = int(record.get("failed") or 0)
    except (TypeError, ValueError):
        failed = 0
    last_import = parse_iso(record.get("last_import"))
    newest = parse_iso(record.get("newest_source"))
    if record.get("error"):
        verdict = "error"
    elif failed > 0:
        verdict = "stale"
    elif pending is None:
        verdict = "unknown"
    elif pending > 0:
        verdict = "pending"
    elif last_import is None:
        verdict = "never"
    else:
        verdict = "ok"
    lag: float | None = None
    if verdict in ("error", "stale", "pending") and newest is not None:
        lag = ((newest - last_import) if last_import else (now - newest)).total_seconds()
        if lag <= 0:
            lag = None
    return AdapterFreshness(
        name=name,
        verdict=verdict,
        last_import=last_import,
        newest_source=newest,
        pending=pending,
        failed=failed,
        lag_seconds=lag,
    )


def count_pending(
    adapter_cls: type,
    config: Mapping[str, Any],
    files_state: Mapping[str, Any],
    record: Mapping[str, Any] | None,
    now: datetime | None = None,
) -> int:
    """Count finished sources that appeared since the adapter's last sync.

    Uses the same discovery and lookback as ``convert_all``. A source counts
    when its ``sync.files`` stamp is missing or differs, it is settled (older
    than ``filters.live_session_minutes``), and it changed after the record's
    ``last_checked``. Discovery errors propagate; the caller reports them.
    """
    now = now or datetime.now(UTC)
    name = adapter_cls.name
    since_dt = resolve_effective_since(None, dict(config), name)
    refs = discover_lookback_refs(adapter_cls(dict(config)), since_dt)
    live_minutes = config.get("filters", {}).get("live_session_minutes", 60)
    settled_before = (now - timedelta(minutes=live_minutes)).timestamp()
    checked = parse_iso((record or {}).get("last_checked"))
    checked_ts = checked.timestamp() if checked else None
    pending = 0
    for ref in refs:
        if ref.mtime > settled_before:
            continue
        if checked_ts is not None and ref.mtime <= checked_ts:
            continue
        stored = mtime_from_state(files_state.get(f"{name}::{ref.key}"))
        if stored is not None and abs(stored - ref.mtime) <= 1e-6:
            continue
        pending += 1
    return pending


def format_age(seconds: float | None) -> str:
    """Compact age: ``5m`` / ``3h`` / ``2d`` / ``3w``; ``-`` when unknown."""
    if seconds is None:
        return "-"
    secs = max(0, int(seconds))
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    if secs < 14 * 86400:
        return f"{secs // 86400}d"
    return f"{secs // (7 * 86400)}w"
