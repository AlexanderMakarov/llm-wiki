"""``llmwiki migrate session-tokens`` — backfill usage/session-tokens.json (#325).

Walks existing ``raw/sessions/*.md`` frontmatter and capable adapter origins
so Analytics Tokens and coverage work for sessions sync would fingerprint-skip.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llmwiki._frontmatter import is_subagent, parse_frontmatter
from llmwiki.adapters import REGISTRY, discover_all, resolve_adapter_name
from llmwiki.convert import (
    _session_key_from_records,
    compute_token_totals,
    filter_records,
    first_record_time,
    latest_record_time,
    subagent_short_id,
)
from llmwiki.session_tokens_usage import (
    emit_session_tokens_sidecar,
    load_session_tokens,
    merge_agent_coverage,
    prune_unmeasured_sessions,
    save_session_tokens,
    session_tokens_batch,
    upsert_session_tokens,
)
from llmwiki.state_store import mtime_to_iso
from llmwiki.token_coverage import (
    placeholder_filter_applies,
    raw_meta_eligible_for_token_known,
    records_eligible_for_token_known,
    resolve_token_known_filter,
)
from llmwiki.viz_tokens import parse_token_totals

_TOKEN_TOTALS_LINE = re.compile(r"^token_totals:\s*.*$", re.MULTILINE)
_TAG_ADAPTER_RE = re.compile(r"^\s*\[([^\]]*)\]\s*$")
_BUCKET_KEYS = ("input", "cache_creation", "cache_read", "output")


def _adapter_name_from_meta(meta: dict[str, Any]) -> str:
    """Map frontmatter ``tags`` to a registry adapter name when possible.

    Requires ``discover_all()`` (or equivalent) so contrib adapters such as
    ``cursor_cli`` are registered; otherwise every session would fall through
    to ``claude_code``.
    """
    raw = meta.get("tags")
    tags: list[str] = []
    if isinstance(raw, list):
        tags = [str(t).strip().strip("'\"") for t in raw]
    elif isinstance(raw, str):
        m = _TAG_ADAPTER_RE.match(raw.strip())
        if m:
            tags = [p.strip().strip("'\"") for p in m.group(1).split(",") if p.strip()]
    for tag in tags:
        for candidate in (tag, tag.replace("-", "_")):
            resolved = resolve_adapter_name(candidate)
            if resolved:
                return resolved
            if candidate in REGISTRY:
                return candidate
    return "claude_code"


def patch_raw_token_totals(text: str, totals: dict[str, int]) -> str:
    """Replace or insert ``token_totals`` in session frontmatter.

    Empty totals remove the frontmatter line so no-usage sessions stay honest.
    """
    if not _totals_nonempty(totals):
        return remove_raw_token_totals(text)
    line = f"token_totals: {json.dumps(totals, sort_keys=False)}"
    if _TOKEN_TOTALS_LINE.search(text):
        return _TOKEN_TOTALS_LINE.sub(line, text, count=1)
    lines = text.splitlines(keepends=True)
    for i, row in enumerate(lines):
        if row.startswith("tool_counts:"):
            lines.insert(i + 1, line + "\n")
            return "".join(lines)
    for i, row in enumerate(lines):
        if row.startswith("---") and i > 0:
            lines.insert(i, line + "\n")
            return "".join(lines)
    return text


def remove_raw_token_totals(text: str) -> str:
    """Drop a ``token_totals:`` frontmatter line when present."""
    if not _TOKEN_TOTALS_LINE.search(text):
        return text
    return _TOKEN_TOTALS_LINE.sub("", text, count=1)


def _last_activity_from_meta(meta: dict[str, Any], fallback_mtime: float) -> str:
    for key in ("ended", "started", "date"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return datetime.fromtimestamp(fallback_mtime, tz=UTC).isoformat()


def _totals_nonempty(totals: dict[str, int]) -> bool:
    return any(int(totals.get(k) or 0) != 0 for k in _BUCKET_KEYS)


def _upsert_from_raw_file(
    vault: Path,
    raw_path: Path,
    *,
    report: dict[str, Any],
) -> None:
    text = raw_path.read_text(encoding="utf-8")
    meta, _body = parse_frontmatter(text)
    totals = parse_token_totals(meta)
    session_key = str(meta.get("sessionId") or raw_path.stem).strip()
    agent = _adapter_name_from_meta(meta)
    # Empty buckets are no usage (#323) — do not inflate coverage ``known``.
    # Filtered / don't-sync sessions with real usage still count via origin
    # metrics_only (locked #325); raw seed does not drop them by lookback.
    if not _totals_nonempty(totals):
        report["raw_skipped_empty"] = int(report.get("raw_skipped_empty") or 0) + 1
        return
    mtime = raw_path.stat().st_mtime
    last_activity = _last_activity_from_meta(meta, mtime)
    if upsert_session_tokens(
        vault,
        session_key=session_key,
        agent=agent,
        totals=totals,
        fingerprint=mtime_to_iso(mtime),
        last_activity=last_activity,
        in_raw=True,
        metrics_only=False,
    ):
        report["raw_upserts"] = int(report.get("raw_upserts") or 0) + 1


def _index_raw_pages(
    sessions_dir: Path,
) -> tuple[dict[str, list[Path]], dict[tuple[str, str], list[Path]]]:
    """Index raw session pages by the origin transcript they came from.

    Subagent transcripts share their parent's ``sessionId``, so main pages are
    keyed by it alone and subagent pages by ``(sessionId, short agent id)``.
    Several pages can claim one key; they are listed by filename.
    """
    main_pages: dict[str, list[Path]] = {}
    subagent_pages: dict[tuple[str, str], list[Path]] = {}
    for path in sorted(sessions_dir.glob("*.md")):
        try:
            meta, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
        except OSError:
            continue
        sid = str(meta.get("sessionId") or "").strip()
        if not sid:
            continue
        if not is_subagent(meta, path):
            main_pages.setdefault(sid, []).append(path)
            continue
        _, marker, short_id = str(meta.get("slug") or "").rpartition("-subagent-")
        if marker and short_id:
            subagent_pages.setdefault((sid, short_id), []).append(path)
    return main_pages, subagent_pages


def _page_has_totals(raw_path: Path) -> bool:
    meta, _ = parse_frontmatter(raw_path.read_text(encoding="utf-8"))
    return _totals_nonempty(parse_token_totals(meta))


def _patch_raw_page(raw_path: Path, totals: dict[str, int], *, dry_run: bool) -> bool:
    """Set a raw page's ``token_totals``; return whether they differ.

    Keeps the page's mtime: synth treats a newer raw mtime as a stale source.
    """
    stat = raw_path.stat()
    text = raw_path.read_text(encoding="utf-8")
    meta, _ = parse_frontmatter(text)
    if parse_token_totals(meta) == totals:
        return False
    if not dry_run:
        raw_path.write_text(patch_raw_token_totals(text, totals), encoding="utf-8")
        os.utime(raw_path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    return True


@dataclass(frozen=True, slots=True)
class _OriginUsage:
    """Measured usage of one origin transcript."""

    session_key: str
    subagent_id: str | None  # None for a main transcript
    totals: dict[str, int]
    fingerprint: str
    last_activity: str


def _backfill_capable_adapter(
    vault: Path,
    adapter_name: str,
    *,
    config: dict[str, Any],
    dry_run: bool,
    report: dict[str, Any],
    main_pages: dict[str, list[Path]],
    subagent_pages: dict[tuple[str, str], list[Path]],
) -> None:
    cls = REGISTRY.get(adapter_name)
    if cls is None:
        return
    adapter = cls(config)
    discover = getattr(adapter, "discover_sessions", None)
    if not callable(discover):
        return
    is_subagent_path = getattr(adapter, "is_subagent", None)
    drop_types = config.get("filters", {}).get("drop_record_types", [])
    origins: list[_OriginUsage] = []
    transcripts_per_key: Counter[tuple[str, str | None]] = Counter()
    for path in discover():
        path = Path(path)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        try:
            records = adapter.load_records(path)
        except OSError:
            report["errors"] = int(report.get("errors") or 0) + 1
            continue
        records = adapter.normalize_records(records)
        records = filter_records(records, drop_types)
        if not records:
            continue
        session_key = _session_key_from_records(records, path)
        subagent_id = (
            subagent_short_id(path, records)
            if callable(is_subagent_path) and is_subagent_path(path)
            else None
        )
        transcripts_per_key[session_key, subagent_id] += 1
        totals = compute_token_totals(records)
        # No LLM usage → do not upsert zeros into known (same rule as raw seed /
        # convert metrics-only). Cursor store.db JSON has no turn usage; hook
        # events (when present) are merged in load_records/normalize.
        if not _totals_nonempty(totals):
            report["origin_skipped_empty"] = (
                int(report.get("origin_skipped_empty") or 0) + 1
            )
            continue
        ended = latest_record_time(records) or first_record_time(records)
        origins.append(
            _OriginUsage(
                session_key=session_key,
                subagent_id=subagent_id,
                totals=totals,
                fingerprint=mtime_to_iso(mtime),
                last_activity=(
                    ended or datetime.fromtimestamp(mtime, tz=UTC)
                ).isoformat(),
            )
        )

    # The usage store has one row per sessionId and the last upsert wins, so
    # main transcripts go after the subagents that share their key.
    origins.sort(key=lambda origin: origin.subagent_id is None)
    measured_mains = {o.session_key for o in origins if o.subagent_id is None}
    page_totals: dict[Path, dict[str, int]] = {}
    ambiguous_pages: set[Path] = set()
    for origin in origins:
        mains = main_pages.get(origin.session_key, [])
        if origin.subagent_id is None:
            pages = mains
            matched = pages[:1]
        else:
            pages = subagent_pages.get((origin.session_key, origin.subagent_id), [])
            matched = pages if len(pages) == 1 else []
        # Transcripts sharing a key (seen with Codex) cannot be told apart, so
        # none of them patches a page.
        if transcripts_per_key[origin.session_key, origin.subagent_id] > 1:
            matched = []
        page_totals.update((page, origin.totals) for page in matched)
        ambiguous_pages.update(page for page in pages if page not in matched)
        if (
            origin.subagent_id is not None
            and mains
            and origin.session_key not in measured_mains
            and _page_has_totals(mains[0])
        ):
            # No main transcript to measure: the main page supplies the row.
            _upsert_from_raw_file(vault, mains[0], report=report)
            continue
        in_raw = bool(pages)
        # Filtered / don't-sync but measurable → metrics_only (locked #325).
        if upsert_session_tokens(
            vault,
            session_key=origin.session_key,
            agent=adapter_name,
            totals=origin.totals,
            fingerprint=origin.fingerprint,
            last_activity=origin.last_activity,
            in_raw=in_raw,
            metrics_only=not in_raw,
        ):
            report["origin_upserts"] = int(report.get("origin_upserts") or 0) + 1
    for raw_path, totals in page_totals.items():
        if _patch_raw_page(raw_path, totals, dry_run=dry_run):
            report["raw_patched"] = int(report.get("raw_patched") or 0) + 1
    report["raw_ambiguous"] = int(report.get("raw_ambiguous") or 0) + len(ambiguous_pages)


# Origin re-read order: smallest / newest token-capable stores first so a
# full migrate surfaces Codex (and similar) before multi-thousand Claude /
# Cursor walks. Override with ``adapters=`` / ``--adapter``.
_DEFAULT_ORIGIN_ADAPTERS: tuple[str, ...] = (
    "codex_cli",
    "claude_code",
    "cursor_cli",
)


def run_migration(
    *,
    vault: Path,
    dry_run: bool = False,
    config: dict[str, Any] | None = None,
    adapters: list[str] | tuple[str, ...] | None = None,
    skip_raw: bool = False,
) -> dict[str, Any]:
    """Backfill ``usage/session-tokens.json`` and optional raw ``token_totals``.

    ``adapters`` limits origin re-read to those names (still registered). When
    omitted, walks :data:`_DEFAULT_ORIGIN_ADAPTERS`. ``skip_raw`` skips the
    raw frontmatter seed — useful for a fast Codex-only origin pass.
    """
    vault = Path(vault)
    sessions_dir = vault / "raw" / "sessions"
    cfg = config if isinstance(config, dict) else {}
    # Contrib adapters (cursor_cli, …) register only after discover_all.
    # Without this, origin re-read is a no-op and tag→agent labeling defaults
    # every session to claude_code.
    discover_all()
    explicit_adapters = adapters is not None
    origin_adapters: tuple[str, ...]
    if adapters is None:
        origin_adapters = _DEFAULT_ORIGIN_ADAPTERS
    else:
        origin_adapters = tuple(str(a).strip() for a in adapters if str(a).strip())
    report: dict[str, Any] = {
        "vault": str(vault),
        "dry_run": dry_run,
        "raw_upserts": 0,
        "raw_skipped_empty": 0,
        "raw_patched": 0,
        "raw_ambiguous": 0,
        "origin_upserts": 0,
        "origin_skipped_empty": 0,
        "errors": 0,
        "origin_adapters": list(origin_adapters),
    }
    from llmwiki.cursor_usage_api import (  # noqa: I001, PLC0415
        apply_api_totals_to_raw_sessions,
        set_active_vault,
        sync_cursor_usage_api,
    )
    from llmwiki.cursor_usage_ledger import (  # noqa: PLC0415
        apply_ledger_totals_to_raw_sessions,
        dry_run_ledger_rows,
        purge_ledger_rows,
        sync_cursor_usage_ledger,
    )

    # One load + one write of usage/session-tokens.json for the whole run. A
    # dry run upserts into the same in-memory store, then discards it, so its
    # raw seed and origin counts account for earlier upserts. Cursor ledger and
    # API counts are estimates.
    with session_tokens_batch(vault, dry_run=dry_run):
        set_active_vault(vault)
        report["ledger_status"] = list(
            sync_cursor_usage_ledger(
                vault, cfg, dry_run=dry_run, force_rescan=not dry_run
            )
        )
        # Dry-run counts must reflect the rescan the real run would save.
        ledger_rows = dry_run_ledger_rows(vault, cfg) if dry_run else None
        # Purge before raw seed so stripped token_totals are not re-upserted.
        stripped, removed = purge_ledger_rows(
            vault, cfg, dry_run=dry_run, by_conv=ledger_rows
        )
        report["ledger_raw_stripped"] = stripped
        report["ledger_removed"] = removed
        patched, upserted = apply_ledger_totals_to_raw_sessions(
            vault, cfg, dry_run=dry_run, by_conv=ledger_rows
        )
        report["ledger_raw_patched"] = patched
        report["ledger_upserts"] = upserted
        for _line in sync_cursor_usage_api(
            vault, cfg, dry_run=dry_run, force_poll=not dry_run
        ):
            pass
        if not dry_run:
            patched, upserted = apply_api_totals_to_raw_sessions(vault, dry_run=False)
            if patched:
                report["raw_patched"] = int(report.get("raw_patched") or 0) + patched
            if upserted:
                report["raw_upserts"] = int(report.get("raw_upserts") or 0) + upserted

        if explicit_adapters:
            unknown = [name for name in origin_adapters if name not in REGISTRY]
            if unknown:
                known = ", ".join(_DEFAULT_ORIGIN_ADAPTERS)
                print(
                    "error: migrate.session_tokens.unknown_adapter: "
                    f"unknown --adapter name(s): {', '.join(unknown)}. "
                    f"Token-capable origin adapters: {known}. "
                    "(error code: migrate.session_tokens.unknown_adapter)",
                    file=sys.stderr,
                )
                report["errors"] = int(report.get("errors") or 0) + len(unknown)
                report["unknown_adapters"] = unknown
                return report
        # One raw page index for the whole run (raw files are patched in place
        # below, never created or renamed).
        main_pages, subagent_pages = _index_raw_pages(sessions_dir)
        if not skip_raw and sessions_dir.is_dir():
            # Main pages go last: they own the row their subagents share.
            mains = {pages[0] for pages in main_pages.values()}
            for raw_path in sorted(sessions_dir.glob("*.md"), key=lambda p: (p in mains, p)):
                try:
                    _upsert_from_raw_file(vault, raw_path, report=report)
                except OSError:
                    report["errors"] = int(report.get("errors") or 0) + 1

        for adapter_name in origin_adapters:
            if adapter_name in REGISTRY:
                _backfill_capable_adapter(
                    vault,
                    adapter_name,
                    config=cfg,
                    dry_run=dry_run,
                    report=report,
                    main_pages=main_pages,
                    subagent_pages=subagent_pages,
                )

        site_dir = vault / "site"
        changed = sum(
            int(report.get(k) or 0)
            for k in ("raw_upserts", "origin_upserts", "ledger_upserts", "ledger_removed")
        )
        # Drop leftover all-zero stubs; then raise known from discovery (no empty stubs).
        if not dry_run:
            refresh_token_coverage_known(vault, cfg, report=report)
            changed += 1
    # Sidecar after the batch has written the store, so it reads what is on disk.
    if not dry_run and site_dir.is_dir() and changed > 0:
        emit_session_tokens_sidecar(vault, site_dir)
    return report


def refresh_token_coverage_known(
    vault: Path,
    config: dict[str, Any],
    *,
    report: dict[str, Any] | None = None,
) -> None:
    """Recompute ``by_agent.known`` from raw + origins (#325 / #355)."""
    discover_all()
    sessions_dir = vault / "raw" / "sessions"
    data = load_session_tokens(vault)
    pruned = prune_unmeasured_sessions(data)
    if report is not None:
        report["pruned_empty"] = pruned
    known_counts, since_by_agent = _coverage_from_origins_and_raw(
        sessions_dir, config, data
    )
    merge_agent_coverage(data, known_counts, since_by_agent=since_by_agent)
    save_session_tokens(vault, data)
    site_dir = vault / "site"
    if site_dir.is_dir():
        emit_session_tokens_sidecar(vault, site_dir)


def _coverage_from_origins_and_raw(
    sessions_dir: Path,
    config: dict[str, Any],
    usage_data: dict[str, Any],
) -> tuple[dict[str, int], dict[str, str]]:
    """Count discoverable sessions per agent for coverage ``known`` (#325).

    When ``filters.exclude_non_usage_from_token_coverage`` is true (default),
    placeholder heuristics apply only to token-capable agents (Claude Code,
    Cursor CLI, Codex CLI). Other sources always count discoverable raw rows.
    ``since`` is the earliest measured day for incomplete agents.
    """
    exclude_non_usage = resolve_token_known_filter(config)
    known: dict[str, int] = {}
    if sessions_dir.is_dir():
        for raw_path in sessions_dir.glob("*.md"):
            try:
                text = raw_path.read_text(encoding="utf-8")
            except OSError:
                continue
            meta, _ = parse_frontmatter(text)
            agent = _adapter_name_from_meta(meta)
            if not raw_meta_eligible_for_token_known(
                meta, exclude_non_usage=exclude_non_usage, agent=agent
            ):
                continue
            known[agent] = int(known.get(agent) or 0) + 1

    drop_types = config.get("filters", {}).get("drop_record_types", [])
    for adapter_name in ("cursor_cli", "claude_code", "codex_cli"):
        cls = REGISTRY.get(adapter_name)
        if cls is None:
            continue
        adapter = cls(config)
        discover = getattr(adapter, "discover_sessions", None)
        if not callable(discover):
            continue
        try:
            paths = list(discover())
        except OSError:
            continue
        origin_eligible = 0
        for path in paths:
            path = Path(path)
            try:
                records = adapter.load_records(path)
            except OSError:
                continue
            records = adapter.normalize_records(records)
            records = filter_records(records, drop_types)
            if not records:
                continue
            if records_eligible_for_token_known(
                records,
                exclude_non_usage=exclude_non_usage,
                agent=adapter_name,
            ):
                origin_eligible += 1
        if not placeholder_filter_applies(adapter_name, exclude_non_usage):
            origin_eligible = len(paths)
        known[adapter_name] = max(int(known.get(adapter_name) or 0), origin_eligible)

    since_by_agent: dict[str, str] = {}
    days = usage_data.get("days") if isinstance(usage_data.get("days"), dict) else {}
    for agent_name in ("cursor_cli", "cursor_ide"):
        agent_days = sorted(
            d
            for d, agents in days.items()
            if isinstance(agents, dict) and agent_name in agents
        )
        if agent_days:
            since_by_agent[agent_name] = agent_days[0]
    return known, since_by_agent


def print_report(report: dict[str, Any]) -> None:
    mode = "dry-run" if report.get("dry_run") else "apply"
    print(f"session-tokens migrate ({mode}) — vault {report.get('vault')}")
    for line in report.get("ledger_status") or []:
        print(f"  {line}")
    print(f"  cursor usage ledger upserts: {report.get('ledger_upserts', 0)}")
    print(f"  cursor usage ledger raw token_totals patched: {report.get('ledger_raw_patched', 0)}")
    print(f"  cursor usage ledger rows removed: {report.get('ledger_removed', 0)}")
    print(f"  cursor usage ledger raw token_totals stripped: {report.get('ledger_raw_stripped', 0)}")
    print(f"  raw frontmatter upserts: {report.get('raw_upserts', 0)}")
    print(f"  raw skipped (empty totals): {report.get('raw_skipped_empty', 0)}")
    print(f"  raw token_totals patched: {report.get('raw_patched', 0)}")
    if report.get("raw_ambiguous"):
        print(f"  raw pages left as is (ambiguous transcript match): {report['raw_ambiguous']}")
    print(f"  origin re-read upserts: {report.get('origin_upserts', 0)}")
    print(f"  origin skipped (empty totals): {report.get('origin_skipped_empty', 0)}")
    if report.get("pruned_empty"):
        print(f"  pruned empty stubs: {report['pruned_empty']}")
    if report.get("errors"):
        print(f"  errors: {report['errors']}")
