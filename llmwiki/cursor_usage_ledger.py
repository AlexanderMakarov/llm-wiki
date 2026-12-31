"""Cursor IDE usage ledger scanner — ``state.vscdb`` bubble token counts (#396).

Read-only scan of global ``cursorDiskKV`` ``bubbleId:*`` rows for
``tokenCount.{inputTokens,outputTokens}``. Aggregates per ``composerId`` (IDE
Composer session id — same as ``cursor_ide`` ``sessionId``). Does not invent
CLI ``store.db`` usage; CLI chat folder UUIDs are not present in this DB.

Precedence vs other Cursor token sources (documented in UPGRADING):

1. Stop-hook / stream-json JSONL (``conversation_id``)
2. This local ledger (``composerId`` / matching ``sessionId``)
3. Opt-in ``cursor_usage_api`` (#356)
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llmwiki.adapters.settings import adapter_enabled_flag
from llmwiki.cursor_token_usage import map_cursor_usage_to_claude_usage
from llmwiki.cursor_usage_api import conversation_has_hook_usage
from llmwiki.cursor_usage_cache import read_cursor_usage
from llmwiki.sync.lookback import resolve_effective_since
from llmwiki.usage import usage_dir

CACHE_NAME = "cursor-usage-ledger-cache.json"
FINGERPRINT_PREFIX = "cursor-usage-ledger:"
_LEDGER_AGENT = "cursor_ide"
_VOLATILE_TTL_SECONDS = 60.0
_BUCKET_KEYS = ("input", "cache_creation", "cache_read", "output")

# Process-local volatile scan cache (mtime/size + short TTL while IDE rewrites DB).
_volatile: dict[str, Any] = {"path": None, "mtime": 0.0, "size": 0, "expires": 0.0, "data": None}


def resolve_cursor_usage_ledger_enabled(config: Mapping[str, Any] | None) -> bool:
    """Default **on** — local read-only; set ``cursor_usage_ledger: false`` to disable."""
    if not isinstance(config, Mapping):
        return True
    raw = config.get("cursor_usage_ledger")
    if raw is None and isinstance(config.get("filters"), Mapping):
        raw = config["filters"].get("cursor_usage_ledger")
    if raw is None:
        return True
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in ("0", "false", "off", "no"):
            return False
        if text in ("1", "true", "on", "yes"):
            return True
    return True


def _cursor_ide_disabled(config: Mapping[str, Any] | None) -> bool:
    cfg = dict(config) if isinstance(config, Mapping) else None
    return adapter_enabled_flag(cfg, _LEDGER_AGENT) is False


def ledger_gate(config: Mapping[str, Any] | None) -> tuple[bool, datetime | None]:
    """Return ``(active, since)`` for ledger upserts under vault settings.

    Inactive when ``cursor_usage_ledger`` is off or ``adapters.cursor_ide`` is
    explicitly disabled. ``since`` is the durable ``cursor_ide`` lookback
    (``adapters.cursor_ide.since`` → ``filters.since``); ``None`` = unlimited.
    Raises :class:`ValueError` on an invalid lookback date.
    """
    if not resolve_cursor_usage_ledger_enabled(config) or _cursor_ide_disabled(config):
        return False, None
    cfg = dict(config) if isinstance(config, Mapping) else None
    return True, resolve_effective_since(None, cfg, _LEDGER_AGENT)


def global_vscdb_path() -> Path:
    return Path.home() / ".config" / "Cursor" / "User" / "globalStorage" / "state.vscdb"


def cache_path(vault: Path) -> Path:
    return usage_dir(vault) / CACHE_NAME


def load_cache(vault: Path) -> dict[str, Any]:
    return _load_cache(vault, reuse=False)


def _load_cache(vault: Path, *, reuse: bool = True) -> dict[str, Any]:
    return read_cursor_usage(cache_path(vault), _parse_cache, empty=_empty_cache, reuse=reuse)


def _empty_cache() -> dict[str, Any]:
    return {"by_conversation": {}, "db_mtime": 0, "db_size": 0}


def _parse_cache(text: str) -> dict[str, Any]:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        return _empty_cache()
    if not isinstance(doc, dict):
        return _empty_cache()
    by_conv = doc.get("by_conversation")
    if not isinstance(by_conv, dict):
        by_conv = {}
    try:
        mtime = float(doc.get("db_mtime") or 0)
    except (TypeError, ValueError):
        mtime = 0.0
    try:
        size = int(doc.get("db_size") or 0)
    except (TypeError, ValueError):
        size = 0
    return {"by_conversation": by_conv, "db_mtime": mtime, "db_size": size}


def save_cache(vault: Path, data: Mapping[str, Any]) -> None:
    d = usage_dir(vault)
    d.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(dict(data), indent=2, ensure_ascii=False) + "\n"
    cache_path(vault).write_text(payload, encoding="utf-8")


def _buckets_from_token_count(inp: int, out: int) -> dict[str, int] | None:
    mapped = map_cursor_usage_to_claude_usage(
        {"inputTokens": max(0, inp), "outputTokens": max(0, out)}
    )
    if not mapped:
        return None
    return {
        "input": int(mapped.get("input_tokens") or 0),
        "cache_creation": int(mapped.get("cache_creation_input_tokens") or 0),
        "cache_read": int(mapped.get("cache_read_input_tokens") or 0),
        "output": int(mapped.get("output_tokens") or 0),
    }


def _merge_bucket(dst: dict[str, int], src: Mapping[str, int]) -> None:
    for key in _BUCKET_KEYS:
        dst[key] = int(dst.get(key) or 0) + int(src.get(key) or 0)


def _parse_bubble_token_count(val: bytes | str | None) -> tuple[int, int] | None:
    if val is None:
        return None
    if isinstance(val, bytes):
        text = val.decode("utf-8", errors="replace")
    else:
        text = str(val)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    tc = obj.get("tokenCount")
    if not isinstance(tc, dict):
        return None
    try:
        inp = int(tc.get("inputTokens") or 0)
        out = int(tc.get("outputTokens") or 0)
    except (TypeError, ValueError):
        return None
    if inp == 0 and out == 0:
        return None
    return inp, out


def scan_global_vscdb(db_path: Path) -> dict[str, Any]:
    """Aggregate measurable bubble ``tokenCount`` per ``composerId``."""
    out: dict[str, Any] = {
        "by_conversation": {},
        "db_mtime": 0.0,
        "db_size": 0,
        "scanned_at": datetime.now(UTC).isoformat(),
    }
    if not db_path.is_file():
        return out
    try:
        st = db_path.stat()
        out["db_mtime"] = st.st_mtime
        out["db_size"] = st.st_size
    except OSError:
        return out

    by_conv: dict[str, dict[str, Any]] = {}
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error:
        return out
    try:
        tables = {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "cursorDiskKV" not in tables:
            return out
        header_last: dict[str, int] = {}
        if "composerHeaders" in tables:
            for cid, last in con.execute(
                "SELECT composerId, lastUpdatedAt FROM composerHeaders"
            ):
                if cid and last is not None:
                    try:
                        header_last[str(cid)] = int(last)
                    except (TypeError, ValueError):
                        pass
        cur = con.execute(
            "SELECT key, value FROM cursorDiskKV WHERE key LIKE 'bubbleId:%'"
        )
        for key, val in cur:
            parts = str(key).split(":", 2)
            if len(parts) < 3:
                continue
            composer_id = parts[1].strip()
            if not composer_id:
                continue
            parsed = _parse_bubble_token_count(val)
            if parsed is None:
                continue
            inp, oout = parsed
            buckets = _buckets_from_token_count(inp, oout)
            if buckets is None:
                continue
            row = by_conv.setdefault(
                composer_id,
                {
                    "totals": {k: 0 for k in _BUCKET_KEYS},
                    "bubble_count": 0,
                    "source": "cursor_usage_ledger",
                },
            )
            _merge_bucket(row["totals"], buckets)
            row["bubble_count"] = int(row.get("bubble_count") or 0) + 1
            if composer_id in header_last:
                row["last_updated_ms"] = header_last[composer_id]
    except sqlite3.Error:
        return out
    finally:
        con.close()

    # Drop empty totals
    cleaned: dict[str, Any] = {}
    for cid, row in by_conv.items():
        totals = row.get("totals")
        if not isinstance(totals, dict):
            continue
        if not any(int(totals.get(k) or 0) for k in _BUCKET_KEYS):
            continue
        cleaned[cid] = row
    out["by_conversation"] = cleaned
    return out


def _volatile_get(db_path: Path) -> dict[str, Any] | None:
    global _volatile
    try:
        st = db_path.stat()
    except OSError:
        return None
    now = time.time()
    if (
        _volatile.get("path") == db_path
        and _volatile.get("mtime") == st.st_mtime
        and _volatile.get("size") == st.st_size
        and now < float(_volatile.get("expires") or 0)
        and isinstance(_volatile.get("data"), dict)
    ):
        return _volatile["data"]
    data = scan_global_vscdb(db_path)
    _volatile = {
        "path": db_path,
        "mtime": st.st_mtime,
        "size": st.st_size,
        "expires": now + _VOLATILE_TTL_SECONDS,
        "data": data,
    }
    return data


def _db_unchanged(cache: Mapping[str, Any], db_path: Path) -> bool:
    try:
        st = db_path.stat()
    except OSError:
        return False
    try:
        return (
            float(cache.get("db_mtime") or 0) == st.st_mtime
            and int(cache.get("db_size") or 0) == st.st_size
        )
    except (TypeError, ValueError):
        return False


def sync_cursor_usage_ledger(
    vault: Path,
    config: Mapping[str, Any] | None,
    *,
    dry_run: bool = False,
    force_rescan: bool = False,
) -> list[str]:
    """Refresh ``usage/cursor-usage-ledger-cache.json`` from global ``state.vscdb``."""
    if not resolve_cursor_usage_ledger_enabled(config):
        return []
    if _cursor_ide_disabled(config):
        return ["cursor usage ledger: skipped (cursor_ide adapter disabled)"]
    try:
        ledger_gate(config)
    except ValueError as e:
        return [f"cursor usage ledger: skipped (invalid cursor_ide lookback: {e})"]
    db_path = global_vscdb_path()
    if not db_path.is_file():
        return ["cursor usage ledger: global state.vscdb not found (skipped)"]

    cache = _load_cache(vault)
    if not force_rescan and _db_unchanged(cache, db_path):
        count = len(cache.get("by_conversation") or {})
        return [f"cursor usage ledger: unchanged ({count} composer thread(s) with tokens)"]

    if dry_run:
        scanned = _volatile_get(db_path) or scan_global_vscdb(db_path)
        n = len(scanned.get("by_conversation") or {})
        return [f"cursor usage ledger: would rescan ({n} composer thread(s) with tokens)"]

    scanned = _volatile_get(db_path) or scan_global_vscdb(db_path)
    save_cache(vault, scanned)
    n = len(scanned.get("by_conversation") or {})
    return [f"cursor usage ledger: merged {n} composer thread(s) with tokens"]


def dry_run_ledger_rows(
    vault: Path, config: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    """``by_conversation`` a forced rescan would save, without writing the cache.

    ``None`` means the real run would keep the on-disk cache (ledger gated off,
    no ``state.vscdb``, or the DB is unchanged since the last saved scan).
    """
    try:
        active, _since = ledger_gate(config)
    except ValueError:
        return None
    db_path = global_vscdb_path()
    if not active or not db_path.is_file() or _db_unchanged(load_cache(vault), db_path):
        return None
    scanned = _volatile_get(db_path) or scan_global_vscdb(db_path)
    by_conv = scanned.get("by_conversation")
    return by_conv if isinstance(by_conv, dict) else {}


def ledger_totals_for_conversation(vault: Path, conversation_id: str) -> dict[str, int] | None:
    cid = (conversation_id or "").strip()
    if not cid or conversation_has_hook_usage(cid):
        return None
    by_conv = _load_cache(vault).get("by_conversation")
    if not isinstance(by_conv, dict):
        return None
    return _ledger_totals_from_row(by_conv.get(cid))


def conversation_ids_with_ledger_usage(vault: Path) -> set[str]:
    """Conversation ids with non-zero ledger totals, from one read of the cache.

    Unlike :func:`conversation_has_ledger_usage` this does not exclude ids the
    hook log already measures; callers that need that check it separately.
    """
    by_conv = _load_cache(vault).get("by_conversation")
    if not isinstance(by_conv, dict):
        return set()
    return {
        cid
        for cid, row in by_conv.items()
        if isinstance(cid, str) and _ledger_totals_from_row(row) is not None
    }


def _ledger_totals_from_row(row: Any) -> dict[str, int] | None:
    if not isinstance(row, dict):
        return None
    totals = row.get("totals")
    if not isinstance(totals, dict):
        return None
    out = {
        "input": int(totals.get("input") or 0),
        "cache_creation": int(totals.get("cache_creation") or 0),
        "cache_read": int(totals.get("cache_read") or 0),
        "output": int(totals.get("output") or 0),
    }
    if not any(out.values()):
        return None
    return out


def usage_records_from_ledger_cache(
    conversation_id: str,
    vault: Path,
) -> list[dict[str, Any]]:
    """One synthetic assistant row when the vault ledger cache has totals."""
    totals = ledger_totals_for_conversation(vault, conversation_id)
    if totals is None:
        return []
    mapped = {
        "input_tokens": totals["input"],
        "cache_creation_input_tokens": totals["cache_creation"],
        "cache_read_input_tokens": totals["cache_read"],
        "output_tokens": totals["output"],
    }
    return [
        {
            "type": "assistant",
            "message": {"role": "assistant", "content": [], "usage": mapped},
            "source": "cursor_usage_ledger",
        }
    ]


def conversation_has_ledger_usage(vault: Path, conversation_id: str) -> bool:
    return ledger_totals_for_conversation(vault, conversation_id) is not None


def _last_activity_from_ledger_row(row: Mapping[str, Any]) -> str | None:
    """Header ``lastUpdatedAt`` as ISO, or ``None`` when the row is undated."""
    try:
        ms = int(row.get("last_updated_ms") or 0)
    except (TypeError, ValueError):
        ms = 0
    if ms > 0:
        return datetime.fromtimestamp(ms / 1000.0, tz=UTC).isoformat()
    return None


def _in_window(last_activity: str | None, since: datetime | None) -> bool:
    """Undated activity never counts as current, even without a lookback."""
    if not last_activity:
        return False
    text = last_activity.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        ts = datetime.fromisoformat(text)
    except ValueError:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return since is None or ts >= since


def _iter_ledger_buckets(by_conv: Mapping[str, Any]):
    """Yield ``(session_key, bucket, row)`` for measurable cache rows."""
    for session_key, row in sorted(by_conv.items()):
        if not isinstance(session_key, str) or not session_key.strip():
            continue
        if not isinstance(row, Mapping):
            continue
        totals = row.get("totals")
        if not isinstance(totals, Mapping):
            continue
        bucket = {k: int(totals.get(k) or 0) for k in _BUCKET_KEYS}
        if not any(bucket.values()):
            continue
        yield session_key.strip(), bucket, row


def _resolve_ledger_row(
    row: Mapping[str, Any], raw_path: Path | None
) -> tuple[str, dict[str, Any], str, str | None]:
    """Return ``(raw_text, raw_meta, agent, last_activity)`` for one ledger row.

    Activity is the raw session's ``ended``/``started``/``date`` when present,
    else the Composer header timestamp, else ``None`` (undated).
    """
    from llmwiki._frontmatter import parse_frontmatter  # noqa: PLC0415
    from llmwiki.migrate_session_tokens import _adapter_name_from_meta  # noqa: PLC0415

    text = ""
    meta: dict[str, Any] = {}
    agent = _LEDGER_AGENT
    last_activity = _last_activity_from_ledger_row(row)
    if raw_path is not None:
        try:
            text = raw_path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        if text:
            meta, _body = parse_frontmatter(text)
            for key in ("ended", "started", "date"):
                val = meta.get(key)
                if isinstance(val, str) and val.strip():
                    last_activity = val.strip()
                    break
            resolved = _adapter_name_from_meta(meta)
            if resolved in ("cursor_ide", "cursor_cli"):
                agent = resolved
    return text, meta, agent, last_activity


def apply_ledger_totals_to_raw_sessions(
    vault: Path,
    config: Mapping[str, Any] | None,
    *,
    dry_run: bool = False,
    by_conv: Mapping[str, Any] | None = None,
) -> tuple[int, int]:
    """Upsert ledger totals for ``sessionId`` keys; hook JSONL still wins.

    Gated by :func:`ledger_gate`: nothing is written when the ledger or the
    ``cursor_ide`` adapter is disabled, and rows whose activity is undated or
    before the ``cursor_ide`` lookback are skipped. ``dry_run`` counts what
    would be patched / upserted without writing. ``by_conv`` replaces the
    on-disk cache rows (see :func:`dry_run_ledger_rows`).
    """
    from llmwiki.adapters import discover_all  # noqa: PLC0415
    from llmwiki.cursor_usage_api import _raw_paths_by_session_id  # noqa: PLC0415
    from llmwiki.migrate_session_tokens import patch_raw_token_totals  # noqa: PLC0415

    try:
        active, since = ledger_gate(config)
    except ValueError:
        return 0, 0
    if not active:
        return 0, 0

    discover_all()
    from llmwiki.session_tokens_usage import (  # noqa: PLC0415
        emit_session_tokens_sidecar,
        upsert_session_tokens,
    )

    if by_conv is None:
        by_conv = _load_cache(vault).get("by_conversation")
    if not isinstance(by_conv, Mapping) or not by_conv:
        return 0, 0

    raw_by_sid = _raw_paths_by_session_id(vault / "raw" / "sessions")
    patched = upserted = 0
    site_dir = vault / "site"

    for session_key, bucket, row in _iter_ledger_buckets(by_conv):
        if conversation_has_hook_usage(session_key):
            continue
        raw_path = raw_by_sid.get(session_key)
        in_raw = raw_path is not None
        metrics_only = not in_raw
        text, meta, agent, last_activity = _resolve_ledger_row(row, raw_path)
        if last_activity is None or not _in_window(last_activity, since):
            continue

        if raw_path is not None and text:
            existing_line = meta.get("token_totals")
            if existing_line is None or not str(existing_line).strip():
                if dry_run:
                    patched += 1
                else:
                    new_text = patch_raw_token_totals(text, bucket)
                    if new_text != text:
                        raw_path.write_text(new_text, encoding="utf-8")
                        patched += 1

        if dry_run:
            upserted += 1
            continue

        fp = f"{FINGERPRINT_PREFIX}{session_key}:{json.dumps(bucket, sort_keys=True)}"
        if upsert_session_tokens(
            vault,
            session_key=session_key,
            agent=agent,
            totals=bucket,
            fingerprint=fp,
            last_activity=last_activity,
            in_raw=in_raw,
            metrics_only=metrics_only,
        ):
            upserted += 1

    if upserted and site_dir.is_dir() and not dry_run:
        emit_session_tokens_sidecar(vault, site_dir)
    return patched, upserted


def purge_ledger_rows(
    vault: Path,
    config: Mapping[str, Any] | None,
    *,
    dry_run: bool = False,
    by_conv: Mapping[str, Any] | None = None,
) -> tuple[int, int]:
    """Remove ledger-sourced Tokens the current gates would no longer write.

    With the gate inactive, every stub whose fingerprint starts with
    :data:`FINGERPRINT_PREFIX` is dropped. With it active, only cache rows the
    lookback rejects are dropped: a ledger-fingerprinted stub, or a
    ``cursor_ide`` stub whose totals equal the cached bucket. A stub absent
    from the cache is kept, since an empty or partial scan (locked or drifted
    ``state.vscdb``, pruned chats) is not a rejection. Raw ``token_totals``
    equal to a rejected bucket are stripped so the raw seed pass does not
    re-add them. ``by_conv`` replaces the on-disk cache rows. Returns
    ``(raw_stripped, sessions_removed)``.
    """
    from llmwiki.cursor_usage_api import _raw_paths_by_session_id  # noqa: PLC0415
    from llmwiki.migrate_session_tokens import remove_raw_token_totals  # noqa: PLC0415
    from llmwiki.session_tokens_usage import (  # noqa: PLC0415
        load_session_tokens,
        rebuild_aggregates_from_sessions,
        save_session_tokens,
    )
    from llmwiki.viz_tokens import parse_token_totals  # noqa: PLC0415

    try:
        active, since = ledger_gate(config)
    except ValueError:
        return 0, 0

    if by_conv is None:
        by_conv = load_cache(vault).get("by_conversation")
    if not isinstance(by_conv, Mapping):
        by_conv = {}

    raw_by_sid = _raw_paths_by_session_id(vault / "raw" / "sessions")
    keep: set[str] = set()
    rejected: dict[str, dict[str, int]] = {}
    raw_stripped = 0
    for session_key, bucket, row in _iter_ledger_buckets(by_conv):
        raw_path = raw_by_sid.get(session_key)
        text, meta, _agent, last_activity = _resolve_ledger_row(row, raw_path)
        if active and _in_window(last_activity, since):
            keep.add(session_key)
            continue
        rejected[session_key] = bucket
        if raw_path is None or not text or parse_token_totals(meta) != bucket:
            continue
        raw_stripped += 1
        if not dry_run:
            raw_path.write_text(remove_raw_token_totals(text), encoding="utf-8")

    data = load_session_tokens(vault)
    sessions = data.get("sessions")
    if not isinstance(sessions, dict):
        return raw_stripped, 0
    drop: list[str] = []
    for key, stub in sessions.items():
        if not isinstance(stub, dict) or key in keep:
            continue
        fp = str(stub.get("fingerprint") or "")
        if fp.startswith(FINGERPRINT_PREFIX) and (not active or key in rejected):
            drop.append(key)
            continue
        bucket = rejected.get(key)
        if bucket is None or stub.get("agent") != _LEDGER_AGENT:
            continue
        stub_totals = stub.get("totals")
        if not isinstance(stub_totals, Mapping):
            continue
        if {k: int(stub_totals.get(k) or 0) for k in _BUCKET_KEYS} == bucket:
            drop.append(key)
    if drop and not dry_run:
        for key in drop:
            del sessions[key]
        rebuild_aggregates_from_sessions(data)
        data["updated_at"] = datetime.now(UTC).isoformat()
        save_session_tokens(vault, data)
    return raw_stripped, len(drop)


def bubble_token_usage_record(rec: Mapping[str, Any]) -> dict[str, int] | None:
    """Map one IDE bubble ``tokenCount`` blob to Claude usage fields."""
    if not isinstance(rec, Mapping):
        return None
    tc = rec.get("tokenCount")
    if not isinstance(tc, Mapping):
        return None
    try:
        inp = int(tc.get("inputTokens") or 0)
        out = int(tc.get("outputTokens") or 0)
    except (TypeError, ValueError):
        return None
    if inp == 0 and out == 0:
        return None
    buckets = _buckets_from_token_count(inp, out)
    if buckets is None:
        return None
    return {
        "input_tokens": buckets["input"],
        "cache_creation_input_tokens": buckets["cache_creation"],
        "cache_read_input_tokens": buckets["cache_read"],
        "output_tokens": buckets["output"],
    }
