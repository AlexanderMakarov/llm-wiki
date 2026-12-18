"""Sync observability — last run, per-adapter counters, quarantined sources.

G-03 (#289): emits a one-screen status report so operators can see
*what synced / what didn't / why*. Reads ``.llmwiki-state.json`` for
the last-sync timestamp + per-adapter counters (written there by
``convert_all``) and ``.llmwiki-quarantine.json`` for the failing
sources.

#691 / #arch-h8: extracted from ``cli.py`` because it's sync-domain
logic, not argparse glue. ``cli.py`` re-exports ``cmd_sync_status``
+ ``resolve_key_exists`` for back-compat.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from llmwiki import quarantine as _q
from llmwiki.adapters.settings import select_sync_adapters
from llmwiki.config_schedule import (
    apply_default_vault,
    resolve_vault_dir,
    synthesis_status_hint,
)
from llmwiki.convert import _resolve_convert_config
from llmwiki.log_reader import recent_events
from llmwiki.state_store import get_state_file, read_state
from llmwiki.sync.freshness import classify, count_pending, format_age


def resolve_key_exists(key: str) -> bool:
    """Check whether a portable state-file key points at an extant file.

    Renamed from `_resolve_key_exists` (no leading underscore at the new
    canonical home; cli.py re-exports under the underscored name).
    """
    if "::" not in key:
        return Path(key).exists()
    _, rel = key.split("::", 1)
    candidate = Path.home() / rel
    return candidate.exists() or Path(rel).exists()


def _age(moment: datetime | None, now: datetime) -> str:
    return f"{format_age((now - moment).total_seconds())} ago" if moment else "never"


def _print_agent_imports(records: object, files_state: dict) -> None:
    """Print the #422 "Agent imports" table for the adapters sync would run.

    One row per adapter: verdict, last import / newest source ages, sources
    pending since the last sync, last sync's failures, and lag. A discovery
    error makes that row ``unknown`` instead of failing the report. No paths
    are printed.
    """
    records = records if isinstance(records, dict) else {}
    try:
        config = _resolve_convert_config(None)
        selected = select_sync_adapters(config)
    except (OSError, ValueError) as e:
        print(f"Agent imports: unavailable ({type(e).__name__})")
        return
    if not selected:
        print("Agent imports: no session-store adapter available on this machine.")
        return
    now = datetime.now(UTC)
    print("Agent imports:")
    header = (
        f"  {'agent':<16}  {'status':<8}  {'last import':>11}  {'newest':>8}  "
        f"{'pending':>7}  {'failed':>6}  {'lag':>5}"
    )
    print(header)
    print("  " + "-" * (len(header) - 2))
    for cls in sorted(selected, key=lambda c: c.name):
        record = records.get(cls.name)
        try:
            pending: int | None = count_pending(cls, config, files_state, record, now)
        except Exception:  # noqa: BLE001 — one adapter's store must not break the report
            pending = None
        row = classify(cls.name, record, pending=pending, now=now)
        status = row.verdict.upper() if row.verdict in ("stale", "error") else row.verdict
        print(
            f"  {cls.name:<16}  {status:<8}  {_age(row.last_import, now):>11}  "
            f"{_age(row.newest_source, now) if row.newest_source else '-':>8}  "
            f"{'?' if row.pending is None else row.pending:>7}  {row.failed:>6}  "
            f"{format_age(row.lag_seconds):>5}"
        )


def cmd_sync_status(args: argparse.Namespace) -> int:
    """Report sync observability — last run, per-adapter counters, quarantined sources."""

    apply_default_vault(args)
    if getattr(args, "vault", None) is None:
        print(
            "error: no vault configured. Pass --vault PATH or set "
            "vault.default_path in config.json.",
            file=sys.stderr,
        )
        return 2
    state_path = get_state_file()

    sync_state: dict = {}
    state: dict = {}
    meta: dict = {}
    counters: dict = {}
    try:
        payload = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        payload = {}
    if isinstance(payload, dict) and isinstance(payload.get("sync"), dict):
        sync_state = payload.get("sync", {})
        state = sync_state.get("files", {}) if isinstance(sync_state, dict) else {}
        meta = sync_state.get("meta", {}) if isinstance(sync_state, dict) else {}
        counters = sync_state.get("counters", {}) if isinstance(sync_state, dict) else {}
    elif isinstance(payload, dict):
        # Back-compat with legacy flat state schema.
        state = {k: v for k, v in payload.items() if isinstance(k, str) and not k.startswith("_")}
        meta = payload.get("_meta", {}) if isinstance(payload.get("_meta"), dict) else {}
        counters = payload.get("_counters", {}) if isinstance(payload.get("_counters"), dict) else {}
    else:
        unified = read_state(state_path)
        sync_state = unified.get("sync", {}) if isinstance(unified, dict) else {}
        state = sync_state.get("files", {}) if isinstance(sync_state, dict) else {}
        meta = sync_state.get("meta", {}) if isinstance(sync_state, dict) else {}
        counters = sync_state.get("counters", {}) if isinstance(sync_state, dict) else {}

    last_sync = meta.get("last_sync")
    if last_sync:
        try:
            ts = datetime.fromisoformat(last_sync.replace("Z", "+00:00"))
            delta = datetime.now(UTC) - ts
            human = f"{int(delta.total_seconds() // 3600)}h ago"
            print(f"Last sync: {last_sync} ({human})")
        except ValueError:
            print(f"Last sync: {last_sync}")
    else:
        print("Last sync: never (or pre-upgrade state file)")

    print()
    if counters:
        print("Adapters:")
        header = (
            f"  {'adapter':<16}  {'discovered':>10}  {'converted':>9}  "
            f"{'unchanged':>9}  {'live':>5}  {'filtered':>8}  {'errored':>7}"
        )
        print(header)
        print("  " + "-" * (len(header) - 2))
        for name, c in sorted(counters.items()):
            print(
                f"  {name:<16}  {c.get('discovered', 0):>10}  "
                f"{c.get('converted', 0):>9}  "
                f"{c.get('unchanged', 0):>9}  "
                f"{c.get('live', 0):>5}  "
                f"{c.get('filtered', 0):>8}  "
                f"{c.get('errored', 0):>7}"
            )
    else:
        print("No per-adapter counters recorded (run `llmwiki sync` first).")

    print()
    _print_agent_imports(sync_state.get("adapters") if isinstance(sync_state, dict) else None, state)

    print()
    orphans = [
        k for k in state.keys()
        if isinstance(k, str) and k.startswith(tuple(f"{n}::" for n in counters))
        and not resolve_key_exists(k)
    ]
    if orphans:
        print(f"Orphan state entries: {len(orphans)} (source path no longer on disk)")

    # Read the module-level default at call time so monkeypatches take effect.
    quar_counts = _q.count_by_adapter()
    if quar_counts:
        total = sum(quar_counts.values())
        print(f"Quarantined sources: {total} "
              f"({', '.join(f'{k}:{v}' for k, v in sorted(quar_counts.items()))})")
    else:
        print("Quarantined sources: 0")

    hint = synthesis_status_hint()
    if hint:
        print()
        print(f"Hint: {hint}")

    if args.recent:
        log_path = resolve_vault_dir(None, None, "wiki", "log.md")
        events = recent_events(log_path, limit=args.recent, operations={"sync", "synthesize"})
        if events:
            print()
            print(f"Recent activity (last {len(events)}):")
            for e in events:
                print(f"  [{e.date.isoformat()}] {e.operation:<12} {e.title}")

    return 0
