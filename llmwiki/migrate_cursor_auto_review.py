"""Let ``sync`` import interactive Cursor CLI chats it skipped as automated (#486).

``sync`` stamps a session it excludes in ``sync.files``, so later runs treat it
as unchanged. This migration drops the stamp of each interactive Cursor CLI
chat whose store records ``approvalMode: auto-review``; the next plain ``sync``
then imports it. Sessions already imported as interactive auto-review chats
keep their stamp. A chat ``sync`` leaves out for another reason, such as
``exclude_empty``, is released again by each run; ``sync`` stamps it again.

Only ``llmwiki-state.json`` (and its sidecar) is written. ``raw/``, ``wiki/``
and the Cursor stores are read-only here. No synthesis backend or network call.

Usage::

    llmwiki migrate cursor-auto-review --vault /path/to/vault --dry-run
    llmwiki migrate cursor-auto-review --vault /path/to/vault
"""

from __future__ import annotations

import shlex
import sqlite3
from pathlib import Path
from typing import Any

from llmwiki.adapters.contrib.cursor_cli import CursorCliAdapter, is_auto_review
from llmwiki.convert import _resolve_convert_config, discover_lookback_refs
from llmwiki.state_store import (
    IncompatibleStateError,
    check_sync_state_compatible,
    read_state,
    update_state,
)
from llmwiki.sync.lookback import resolve_effective_since

_ADAPTER = "cursor_cli"
_FRONTMATTER_KEYS = frozenset({"sessionId", "approvalMode", "is_headless"})


def _read_frontmatter_fields(path: Path) -> dict[str, str]:
    """Read the few frontmatter fields this migration needs, stopping at the closing fence."""
    fields: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", errors="replace") as fh:
        if fh.readline().strip() != "---":
            return {}
        for line in fh:
            if line.strip() == "---":
                break
            key, sep, value = line.partition(":")
            if sep and key in _FRONTMATTER_KEYS:
                fields[key] = value.strip().strip("\"'")
    return fields


def _imported_session_ids(sessions_dir: Path, errors: list[str]) -> set[str]:
    """Session ids whose raw copy is already an interactive auto-review chat."""
    imported: set[str] = set()
    for path in sorted(sessions_dir.rglob("*.md")):
        try:
            fields = _read_frontmatter_fields(path)
        except OSError as exc:
            errors.append(f"{path}: {exc}")
            continue
        session_id = fields.get("sessionId")
        if (
            session_id
            and is_auto_review(fields.get("approvalMode"))
            and fields.get("is_headless", "").lower() == "false"
        ):
            imported.add(session_id)
    return imported


def run_migration(*, vault: Path, dry_run: bool = False) -> dict[str, Any]:
    """Drop the sync stamps of interactive auto-review Cursor CLI chats.

    ``checked`` counts the stamped Cursor CLI sessions examined, ``released``
    lists the state keys dropped (or that would be, with ``dry_run``). A store
    that cannot be read goes to ``errors`` and keeps its stamp.
    """
    vault = Path(vault).expanduser().resolve()
    state_file = vault / "llmwiki-state.json"
    errors: list[str] = []
    report: dict[str, Any] = {
        "vault": str(vault),
        "dry_run": dry_run,
        "checked": 0,
        "released": [],
        "already_imported": 0,
        "errors": errors,
    }
    if not vault.is_dir():
        errors.append(f"missing vault: {vault}")
        return report
    try:
        check_sync_state_compatible(state_file)
    except IncompatibleStateError as exc:
        errors.append(str(exc))
        return report

    stamps = read_state(state_file)["sync"]["files"]
    if not any(key.startswith(f"{_ADAPTER}::") for key in stamps):
        return report

    try:
        config = _resolve_convert_config(None)
        since_dt = resolve_effective_since(None, config, _ADAPTER)
        adapter = CursorCliAdapter(config)
        refs = discover_lookback_refs(adapter, since_dt)
    except (OSError, ValueError) as exc:
        errors.append(f"could not list Cursor CLI sessions: {exc}")
        return report

    candidates: list[tuple[str, str]] = []
    for ref in refs:
        key = f"{_ADAPTER}::{ref.key}"
        if key not in stamps:
            continue
        report["checked"] += 1
        try:
            meta = adapter.read_audit_record(ref.locator)
        except (OSError, sqlite3.Error) as exc:
            errors.append(f"{ref.locator}: {exc}")
            continue
        if (
            meta is not None
            and is_auto_review(meta.get("approvalMode"))
            and not adapter.is_headless_session([meta])
        ):
            candidates.append((key, str(meta.get("sessionId") or "")))
    if not candidates:
        return report

    imported = _imported_session_ids(vault / "raw" / "sessions", errors)
    released = [key for key, session_id in candidates if session_id not in imported]
    report["released"] = released
    report["already_imported"] = len(candidates) - len(released)
    if dry_run or not released:
        return report

    def _drop_stamps(state: dict[str, Any]) -> dict[str, Any]:
        for key in released:
            state["sync"]["files"].pop(key, None)
        return state

    update_state(_drop_stamps, state_file)
    return report


def print_report(report: dict[str, Any]) -> None:
    """Print an operator-facing summary."""
    released = report["released"]
    label = "would release:" if report["dry_run"] else "released:"
    print(f"vault:             {report['vault']}")
    print(f"dry_run:           {report['dry_run']}")
    print(f"checked:           {report['checked']}")
    print(f"already imported:  {report['already_imported']}")
    print(f"{label:<18} {len(released)}")
    for key in released[:10]:
        print(f"  - {key}")
    if len(released) > 10:
        print(f"  … and {len(released) - 10} more")
    if report["errors"]:
        print(f"errors:            {len(report['errors'])}")
        for err in report["errors"][:10]:
            print(f"  ! {err}")
    if report["dry_run"]:
        print("dry run: nothing was written")
    if released:
        vault = shlex.quote(report["vault"])
        if report["dry_run"]:
            print("next: re-run without --dry-run, then import the released sessions:")
        else:
            print("next: import the released sessions:")
        print(f"  llmwiki sync --adapter cursor_cli --vault {vault}")
    elif not report["errors"]:
        print("nothing to migrate: no skipped interactive Cursor CLI sessions")
