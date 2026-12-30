"""Vault-wide session token totals in a single ``usage/session-tokens.json`` (#325)."""
from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llmwiki.usage import usage_dir

SESSION_TOKENS_NAME = "session-tokens.json"
SIDECAR_GLOBAL = "LLMWIKI_SESSION_TOKENS"
_BUCKET_KEYS = ("input", "cache_creation", "cache_read", "output")

#: Open :func:`session_tokens_batch` documents, keyed by resolved vault path.
#: Each entry: ``data`` (the document), ``dirty`` (write on exit),
#: ``stale`` (aggregates need a rebuild after in-memory upserts).
_BATCHES: dict[Path, dict[str, Any]] = {}


def _iso_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _empty_buckets() -> dict[str, int]:
    return {k: 0 for k in _BUCKET_KEYS}


def _bucket_sum(buckets: Mapping[str, Any]) -> int:
    return sum(int(buckets.get(k) or 0) for k in _BUCKET_KEYS)


def _add_buckets(dst: dict[str, int], src: Mapping[str, Any]) -> None:
    for key in _BUCKET_KEYS:
        dst[key] = int(dst.get(key) or 0) + int(src.get(key) or 0)


def _sub_buckets(dst: dict[str, int], src: Mapping[str, Any]) -> None:
    for key in _BUCKET_KEYS:
        dst[key] = int(dst.get(key) or 0) - int(src.get(key) or 0)


def _normalize_buckets(raw: Mapping[str, Any] | None) -> dict[str, int]:
    out = _empty_buckets()
    if not isinstance(raw, Mapping):
        return out
    for key in _BUCKET_KEYS:
        out[key] = int(raw.get(key) or 0)
    return out


def _is_measured(totals: Mapping[str, Any]) -> bool:
    return any(int(totals.get(k) or 0) != 0 for k in _BUCKET_KEYS)


def usage_path(vault: Path) -> Path:
    return usage_dir(vault) / SESSION_TOKENS_NAME


def _empty_document() -> dict[str, Any]:
    totals = _empty_buckets()
    totals["sum"] = 0
    return {
        "totals": totals,
        "by_agent": {},
        "days": {},
        "sessions": {},
        "attribution": {"day_rule": "last_activity_utc", "timezone": "UTC"},
        "updated_at": "",
    }


def _ensure_shape(raw: dict[str, Any]) -> dict[str, Any]:
    out = _empty_document()
    if isinstance(raw.get("totals"), dict):
        out["totals"].update(_normalize_buckets(raw["totals"]))
        out["totals"]["sum"] = _bucket_sum(out["totals"])
    if isinstance(raw.get("by_agent"), dict):
        out["by_agent"] = raw["by_agent"]
    if isinstance(raw.get("days"), dict):
        out["days"] = raw["days"]
    if isinstance(raw.get("sessions"), dict):
        out["sessions"] = raw["sessions"]
    if isinstance(raw.get("attribution"), dict):
        out["attribution"].update(raw["attribution"])
    if isinstance(raw.get("updated_at"), str):
        out["updated_at"] = raw["updated_at"]
    return out


def day_from_last_activity(iso_or_datetime: str | datetime) -> str:
    """UTC calendar day for last-activity attribution."""
    if isinstance(iso_or_datetime, datetime):
        ts = iso_or_datetime
    else:
        text = iso_or_datetime.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        ts = datetime.fromisoformat(text)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    else:
        ts = ts.astimezone(UTC)
    return ts.date().isoformat()


def prune_unmeasured_sessions(data: dict[str, Any]) -> int:
    """Drop session stubs whose totals are all zero. Returns how many were removed.

    Empty stubs inflate coverage ``known`` without contributing Tokens (#323 / #325).
    """
    sessions = data.get("sessions")
    if not isinstance(sessions, dict):
        return 0
    drop = [
        key
        for key, stub in sessions.items()
        if not isinstance(stub, dict) or not _is_measured(stub.get("totals") or {})
    ]
    for key in drop:
        del sessions[key]
    if drop:
        rebuild_aggregates_from_sessions(data)
        data["updated_at"] = _iso_now()
    return len(drop)


def rebuild_aggregates_from_sessions(data: dict[str, Any]) -> None:
    """Recompute ``totals``, ``by_agent``, and ``days`` from the session ledger.

    Preserves per-agent ``known`` (when higher than measured) and ``since``
    from a prior document so coverage can count discoverable-but-unmeasured
    sessions without storing empty stubs (#325).
    """
    sessions = data.get("sessions")
    if not isinstance(sessions, dict):
        sessions = {}
        data["sessions"] = sessions

    prev_by_agent = data.get("by_agent") if isinstance(data.get("by_agent"), dict) else {}

    totals = _empty_buckets()
    totals["sum"] = 0
    by_agent: dict[str, Any] = {}
    days: dict[str, Any] = {}

    for stub in sessions.values():
        if not isinstance(stub, dict):
            continue
        agent = stub.get("agent")
        if not isinstance(agent, str) or not agent:
            continue
        day = stub.get("day")
        if not isinstance(day, str) or not day:
            continue
        bucket = _normalize_buckets(stub.get("totals"))
        # Ledger may still hold pre-#325 zero stubs; never count them as known.
        if not _is_measured(bucket):
            continue

        _add_buckets(totals, bucket)
        agent_row = by_agent.setdefault(
            agent,
            {"measured": 0, "known": 0, "totals": _empty_buckets()},
        )
        agent_row["measured"] = int(agent_row.get("measured") or 0) + 1
        # known floor = measured; discoverable extras applied via merge_agent_coverage
        agent_row["known"] = int(agent_row.get("measured") or 0)
        _add_buckets(agent_row["totals"], bucket)

        day_row = days.setdefault(day, {})
        agent_day = day_row.setdefault(agent, _empty_buckets())
        _add_buckets(agent_day, bucket)
        agent_day["sum"] = _bucket_sum(agent_day)

    totals["sum"] = _bucket_sum(totals)
    for agent, agent_row in by_agent.items():
        if isinstance(agent_row.get("totals"), dict):
            agent_row["totals"]["sum"] = _bucket_sum(agent_row["totals"])
        prev = prev_by_agent.get(agent) if isinstance(prev_by_agent.get(agent), dict) else {}
        prev_known = int(prev.get("known") or 0)
        measured = int(agent_row.get("measured") or 0)
        agent_row["known"] = max(measured, prev_known)
        since = prev.get("since")
        if isinstance(since, str) and since.strip():
            agent_row["since"] = since.strip()

    # Agents with known-only coverage (no measured stubs yet) stay visible.
    for agent, prev in prev_by_agent.items():
        if agent in by_agent or not isinstance(prev, dict):
            continue
        prev_known = int(prev.get("known") or 0)
        if prev_known <= 0:
            continue
        row: dict[str, Any] = {
            "measured": 0,
            "known": prev_known,
            "totals": _empty_buckets(),
        }
        row["totals"]["sum"] = 0
        since = prev.get("since")
        if isinstance(since, str) and since.strip():
            row["since"] = since.strip()
        by_agent[agent] = row

    data["totals"] = totals
    data["by_agent"] = by_agent
    data["days"] = days


def merge_agent_coverage(
    data: dict[str, Any],
    known_by_agent: Mapping[str, int],
    *,
    since_by_agent: Mapping[str, str] | None = None,
) -> None:
    """Raise ``by_agent[*].known`` from discovery counts; optional ``since`` dates."""
    by_agent = data.setdefault("by_agent", {})
    if not isinstance(by_agent, dict):
        by_agent = {}
        data["by_agent"] = by_agent
    for agent, known in known_by_agent.items():
        if not isinstance(agent, str) or not agent:
            continue
        try:
            known_n = int(known)
        except (TypeError, ValueError):
            continue
        if known_n < 0:
            continue
        row = by_agent.get(agent)
        if not isinstance(row, dict):
            row = {"measured": 0, "known": 0, "totals": _empty_buckets()}
            row["totals"]["sum"] = 0
            by_agent[agent] = row
        measured = int(row.get("measured") or 0)
        row["known"] = max(measured, int(row.get("known") or 0), known_n)
    if since_by_agent:
        for agent, since in since_by_agent.items():
            if not isinstance(agent, str) or not isinstance(since, str):
                continue
            since = since.strip()
            if not since:
                continue
            row = by_agent.get(agent)
            if not isinstance(row, dict):
                row = {"measured": 0, "known": 0, "totals": _empty_buckets()}
                row["totals"]["sum"] = 0
                by_agent[agent] = row
            row["since"] = since


def _batch_for(vault: Path) -> dict[str, Any] | None:
    return _BATCHES.get(Path(vault).resolve()) if _BATCHES else None


@contextmanager
def session_tokens_batch(vault: Path, *, dry_run: bool = False) -> Iterator[None]:
    """Load ``session-tokens.json`` once, write it once, for a block of upserts.

    Inside the block, :func:`load_session_tokens`, :func:`save_session_tokens`
    and :func:`upsert_session_tokens` work on one in-memory document instead of
    re-reading and rewriting the whole file per session. On exit (also after an
    error or Ctrl+C) aggregates are rebuilt if needed and the file is saved
    once. Re-entrant: a nested block for the same vault joins the outer one.
    With ``dry_run`` the in-memory document is discarded instead of saved.
    """
    key = Path(vault).resolve()
    if key in _BATCHES:
        yield
        return
    _BATCHES[key] = {"data": _read_document(vault), "dirty": False, "stale": False}
    try:
        yield
    finally:
        batch = _BATCHES.pop(key)
        if batch["dirty"] and not dry_run:
            if batch["stale"]:
                rebuild_aggregates_from_sessions(batch["data"])
            _write_document(vault, batch["data"])


def load_session_tokens(vault: Path) -> dict[str, Any]:
    """Return the vault's token store with aggregates rebuilt from ``sessions``."""
    batch = _batch_for(vault)
    if batch is not None:
        if batch["stale"]:
            rebuild_aggregates_from_sessions(batch["data"])
            batch["stale"] = False
        return batch["data"]
    return _read_document(vault)


def _read_document(vault: Path) -> dict[str, Any]:
    path = usage_path(vault)
    if not path.is_file():
        return _empty_document()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_document()
    if not isinstance(raw, dict):
        return _empty_document()
    data = _ensure_shape(raw)
    rebuild_aggregates_from_sessions(data)
    return data


def save_session_tokens(vault: Path, data: dict[str, Any]) -> None:
    """Persist atomically (temp file + ``os.replace``); deferred inside a batch."""
    batch = _batch_for(vault)
    if batch is not None:
        batch["data"] = data
        batch["dirty"] = True
        batch["stale"] = False
        return
    _write_document(vault, data)


def _write_document(vault: Path, data: dict[str, Any]) -> None:
    d = usage_dir(vault)
    d.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".session-tokens-", suffix=".tmp")
    target = d / SESSION_TOKENS_NAME
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, target)
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def _subtract_session_contribution(data: dict[str, Any], stub: Mapping[str, Any]) -> None:
    agent = stub.get("agent")
    day = stub.get("day")
    if not isinstance(agent, str) or not isinstance(day, str):
        return
    totals = _normalize_buckets(stub.get("totals"))
    _sub_buckets(data["totals"], totals)
    data["totals"]["sum"] = _bucket_sum(data["totals"])

    days = data["days"]
    if isinstance(days.get(day), dict) and isinstance(days[day].get(agent), dict):
        _sub_buckets(days[day][agent], totals)
        days[day][agent]["sum"] = _bucket_sum(days[day][agent])


def upsert_session_tokens(
    vault: Path,
    *,
    session_key: str,
    agent: str,
    totals: Mapping[str, int],
    fingerprint: str,
    last_activity: str,
    in_raw: bool = False,
    metrics_only: bool = False,
) -> bool:
    """Insert or update one session stub.

    Returns ``False`` when both the fingerprint and the totals are unchanged.
    """
    batch = _batch_for(vault)
    data = batch["data"] if batch is not None else load_session_tokens(vault)
    sessions = data["sessions"]
    if not isinstance(sessions, dict):
        sessions = {}
        data["sessions"] = sessions

    existing = sessions.get(session_key)
    bucket = _normalize_buckets(totals)
    if (
        isinstance(existing, dict)
        and existing.get("fingerprint") == fingerprint
        and _normalize_buckets(existing.get("totals")) == bucket
    ):
        return False

    if isinstance(existing, dict) and batch is None:
        _subtract_session_contribution(data, existing)

    day = day_from_last_activity(last_activity)
    sessions[session_key] = {
        "agent": agent,
        "day": day,
        "totals": bucket,
        "fingerprint": fingerprint,
        "last_activity": last_activity,
        "in_raw": bool(in_raw),
        "metrics_only": bool(metrics_only),
    }
    data["updated_at"] = _iso_now()
    if batch is not None:
        batch["dirty"] = True
        batch["stale"] = True
        return True

    rebuild_aggregates_from_sessions(data)
    save_session_tokens(vault, data)
    return True


def public_session_tokens_snapshot(data: Mapping[str, Any]) -> dict[str, Any]:
    """Aggregates safe to publish under ``site/`` (no per-session ledger)."""
    totals = data.get("totals") if isinstance(data.get("totals"), Mapping) else {}
    by_agent = data.get("by_agent") if isinstance(data.get("by_agent"), Mapping) else {}
    days = data.get("days") if isinstance(data.get("days"), Mapping) else {}
    attribution = (
        data.get("attribution") if isinstance(data.get("attribution"), Mapping) else {}
    )
    updated = data.get("updated_at") if isinstance(data.get("updated_at"), str) else ""
    return {
        "totals": dict(totals),
        "by_agent": dict(by_agent),
        "days": dict(days),
        "attribution": dict(attribution),
        "updated_at": updated,
    }


def emit_session_tokens_sidecar(vault: Path, site_dir: Path) -> None:
    """Write slim ``site/session-tokens.js`` (aggregates only — no ``sessions``)."""
    if not site_dir.is_dir():
        return
    data = load_session_tokens(vault)
    payload = json.dumps(public_session_tokens_snapshot(data), separators=(",", ":"))
    sidecar = f"window.{SIDECAR_GLOBAL} = {payload};\n"
    out = site_dir / "session-tokens.js"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(sidecar, encoding="utf-8")
