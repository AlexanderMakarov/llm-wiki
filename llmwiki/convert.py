"""Convert agent session transcripts (.jsonl) to Karpathy-style markdown.

Called by `llmwiki sync`. Reads from the adapters in `llmwiki.adapters` and
writes clean, frontmatter-tagged markdown under `raw/sessions/`.

The conversion is idempotent: state is tracked in `.llmwiki-state.json` by
mtime, so re-running on unchanged files is a fast no-op.
"""

from __future__ import annotations

import copy
import fnmatch as _fnmatch  # #py-m11 (#597): module-level alias
import hashlib
import inspect
import json
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from llmwiki import REPO_ROOT
from llmwiki.adapters import REGISTRY, discover_adapters, discover_contrib  # noqa: F401 — test/back-compat surface
from llmwiki.adapters.base import portable_session_key_fragment
from llmwiki.adapters.settings import select_sync_adapters, skipped_sync_adapters
from llmwiki.agent_label import adapter_label
from llmwiki.config_schedule import resolve_vault_dir, user_config_path
from llmwiki.cursor_usage_api import (
    apply_api_totals_to_raw_sessions,
    set_active_vault,
    sync_cursor_usage_api,
)
from llmwiki.cursor_usage_ledger import (
    apply_ledger_totals_to_raw_sessions,
    sync_cursor_usage_ledger,
)
from llmwiki.path_names import bounded_filename
from llmwiki.quarantine import add_entry as _quarantine_add
from llmwiki.quarantine import clear_entry as _quarantine_clear
from llmwiki.session_tokens_usage import emit_session_tokens_sidecar, upsert_session_tokens, usage_path
from llmwiki.slugs import project_slug_from_native_cwd
from llmwiki.state_store import mtime_from_state, mtime_to_iso
from llmwiki.state_store import read_state as _read_unified_state
from llmwiki.state_store import resolve_state_file as _resolve_state_file
from llmwiki.state_store import update_state as _update_unified_state
from llmwiki.sync.lookback import gc_sync_files_for_lookback, resolve_effective_since
from llmwiki.synth.pipeline import resolve_include_subagents

DEFAULT_CONFIG_FILE = REPO_ROOT / "examples" / "sessions_config.json"
DEFAULT_OUT_DIR = REPO_ROOT / "raw" / "sessions"
DEFAULT_IGNORE_FILE = REPO_ROOT / ".llmwikiignore"

DEFAULT_CONFIG: dict[str, Any] = {
    "filters": {
        "live_session_minutes": 60,
        "include_projects": [],
        "exclude_projects": [],
        "drop_record_types": ["queue-operation", "file-history-snapshot", "progress"],
        # #8: drop headless `claude -p` / Agent-SDK sessions. Default-on —
        # they are not coding sessions worth a wiki page, and headless
        # ingestion creates a synthesis feedback loop when the synthesizer
        # shells out to `claude -p` (each synth run is logged as a session).
        "exclude_headless": True,
        # #188: skip transcripts with no user message and no tool call — aborted
        # launches and other content-free rows have nothing worth a wiki page
        # and pollute harvest citation counts when synthesized.
        "exclude_empty": True,
        # #8: optionally drop sessions run from a throwaway temp cwd (/tmp,
        # /var/folders). Default-OFF: a git worktree under /tmp is often
        # real work, so we don't silently drop it. Opt in if your temp dirs
        # only ever hold e2e/scratch junk.
        "exclude_temp_cwd": False,
        # #30: what to do with subagent transcripts (is_subagent: true).
        #   "all"      — sync AND synthesize them like any session.
        #   "only-raw" — sync into raw/ but SKIP in synthesize/queue backlog;
        #                the parent session's synthesis already covers them.
        #                DEFAULT.
        #   "off"      — don't convert them at all (only the ~500-char excerpt
        #                in the coordinator's transcript survives).
        "include_subagents": "only-raw",
    },
    "redaction": {
        # #253: a private vault keeps real home paths in raw/. Set true to
        # rewrite the home-path username to replacement_username before
        # sharing raw/ or publishing the site. Token/email redaction below
        # runs regardless of this flag.
        "redact_username": False,
        "real_username": "",
        "replacement_username": "USER",
        "extra_patterns": [
            r"(?i)(api[_-]?key|secret|token|bearer|password)[\"'\s:=]+[\w\-\.]{8,}",
            r"sk-[A-Za-z0-9]{20,}",
            r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
        ],
    },
    "truncation": {
        "tool_result_chars": 500,
        "bash_stdout_lines": 5,
        "write_content_preview_lines": 5,
        "user_prompt_chars": 4000,
        "assistant_text_chars": 8000,
    },
    "drop_thinking_blocks": True,
}


# ─── config + state ────────────────────────────────────────────────────────

def load_config(path: Path) -> dict[str, Any]:
    # #arch-l6 (#628): the json.loads(json.dumps(...)) idiom was a
    # round-trip deep-copy from the era before copy.deepcopy was a
    # builtin import. copy.deepcopy is ~5× faster and avoids the
    # implicit "JSON-serializable types only" constraint.
    cfg: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
    if path.exists():
        try:
            user = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"  warning: bad config {path}: {e}", file=sys.stderr)
            return cfg
        for section, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(value)
            else:
                cfg[section] = value
    _ensure_real_username(cfg)
    return cfg


def _ensure_real_username(cfg: dict[str, Any]) -> None:
    """Fill ``redaction.real_username`` from the environment when empty (#489, #56).

    The previous logic was ``os.environ["USER"] or Path.home().name``.
    Two failure modes that bit users in the wild:

    1. **Windows.** Windows uses ``USERNAME``, not ``USER``. The env
       var lookup returns empty, the fallback returns
       ``Path.home().name`` — which is the user's actual name, fine
       on a real desktop but the redactor then matches the *short*
       string in path components anywhere in transcripts. On a
       Windows machine where the user's name is short (e.g. "AB")
       this flagged unrelated path tokens.
    2. **Stripped Docker images / CI.** ``USER`` is unset and
       ``Path.home()`` returns ``/`` or ``/root``; ``Path("/").name``
       is empty, but ``Path("/root").name`` is ``"root"`` — every
       ``/Users/root/`` and ``/home/root/`` path got rewritten as
       ``/Users/USER/`` even when the actual transcript author had
       a totally different username.

    Fix: prefer ``USER`` (Unix) → ``USERNAME`` (Windows) →
    ``Path.home().name`` *only if it's at least 3 chars long*.
    Anything shorter is too risky as a substring rewrite target;
    leave the field empty and let the user opt in via config.

    #56: also re-run after config overlay. ``examples/sessions_config.json``
    ships ``"real_username": ""`` as a "please auto-detect" placeholder;
    users who copy that block into root ``config.json`` would otherwise
    wipe the value ``load_config`` already filled, so username redaction
    (``redact_username: true``) and build-time cwd restore would see an
    empty name.
    """
    red = cfg.setdefault("redaction", {})
    if red.get("real_username"):
        return
    try:
        candidate = (
            os.environ.get("USER")
            or os.environ.get("USERNAME")
            or ""
        ).strip()
        if not candidate:
            home_name = Path.home().name.strip()
            # Only trust the home-dir name when it's not a generic
            # container default and is long enough to be specific.
            if len(home_name) >= 3 and home_name.lower() not in (
                "root", "user", "users", "home", "ubuntu",
            ):
                candidate = home_name
        red["real_username"] = candidate
    except Exception:
        pass


def _overlay_config_file(cfg: dict[str, Any], path: Path) -> None:
    """Section-wise merge of ``path``'s JSON over ``cfg`` in place (#25).

    Mirrors ``load_config``'s merge (and ``_load_sessions_config``'s): dict
    sections are ``.update``d so keys the overlay omits survive; everything
    else is replaced. Missing/unreadable files are a no-op.
    """
    if not path.exists():
        return
    try:
        user = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"  warning: bad config {path}: {e}", file=sys.stderr)
        return
    if not isinstance(user, dict):
        return
    for section, value in user.items():
        if isinstance(value, dict) and isinstance(cfg.get(section), dict):
            cfg[section].update(value)
        else:
            cfg[section] = value


def _resolve_convert_config(config_file: Path | None) -> dict[str, Any]:
    """Resolve the effective convert-time config (#25).

    With no explicit ``config_file`` — the ``sync`` and queue default — merge
    the user's gitignored root ``config.json`` over the shipped
    ``examples/sessions_config.json`` so ``filters`` overrides (exclude_temp_cwd,
    exclude_headless, drop_record_types, …) actually reach the convert path.
    This matches ``config_schedule._load_sessions_config``, which the
    synth/schedule paths already use — before #25 the two loaders disagreed and
    ``config.json`` filters silently no-op'd on sync.

    An explicit ``config_file`` stays a single-file read, for ``--config``
    callers and test isolation. Paths are read from the module globals at call
    time so an external vault / test fixture can redirect them.
    """
    if config_file is not None:
        return load_config(config_file)
    cfg = load_config(DEFAULT_CONFIG_FILE)
    _overlay_config_file(cfg, user_config_path())
    # #56: overlay may have re-emptied real_username with the examples
    # placeholder; re-autodetect so restore/redact stay consistent.
    _ensure_real_username(cfg)
    return cfg


def _raw_write_guard(
    out_path: Path,
    *,
    force: bool,
    source: str,
    adapter_name: str,
    owned: bool = False,
) -> None:
    """Hard-guard raw/ immutability (#326).

    CLAUDE.md says "raw/ is immutable" but today the invariant is
    enforced only by the mtime state file.  This helper turns it into
    a runtime check: if ``out_path`` already exists and ``force`` is
    False, raise ``FileExistsError`` so the caller can quarantine +
    skip instead of silently overwriting.

    Bypass via ``llmwiki sync --force``, or ``owned=True`` when the
    caller has verified (by frontmatter ``sessionId``) that the
    existing file is this same source's own prior output — updating a
    session's own page in place is a re-conversion, not a violation
    of another source's data.
    """
    if not out_path.exists() or force or owned:
        return
    raise FileExistsError(
        f"refusing to overwrite existing raw file {out_path} "
        f"(source: {source}, adapter: {adapter_name}); "
        f"pass --force to bypass or delete the file first"
    )


def _portable_state_key(adapter_name: str, path: Path) -> str:
    """Return a portable state-file key for ``path`` (G-04 · #290).

    Keys used to be absolute filesystem paths, which broke when the
    repo moved between machines and also leaked the operator's home
    directory if the state file was ever accidentally committed.  The
    new format is ``<adapter>::<relative-path-under-home-or-repo>``.

    Examples:
      - ``claude_code::.claude/projects/-Users-…/session.jsonl``
      - ``obsidian::Documents/Obsidian Vault/Daily/2026-04-19.md``
      - ``codex_cli::.codex/sessions/abc.jsonl``

    When ``path`` is outside the user's home, the absolute path is
    preserved so we don't silently lose a key.  The prefix still names
    the adapter so two adapters can't collide on the same file.

    Non-file sessions (#2 ``SessionRef``) use ``f"{adapter}::{ref.key}"``
    directly; this helper remains for path-based callers and migration.
    """
    return f"{adapter_name}::{portable_session_key_fragment(path)}"


def _migrate_legacy_state(
    raw: dict[str, Any], adapter_names: Iterable[str]
) -> tuple[dict[str, Any], int]:
    """One-shot migration from the old absolute-path schema.

    Returns ``(migrated_state, migrated_count)`` so the caller can log
    how many keys changed.  Entries already in the new
    ``<adapter>::<relpath>`` shape pass through untouched.  Entries
    whose key looks like an absolute filesystem path get mapped to the
    new shape by matching adapter sub-strings (``"/.claude/projects/"``
    → ``claude_code``, ``"/.codex/sessions/"`` → ``codex_cli``, etc.).
    """
    out: dict[str, Any] = {}
    migrated = 0
    # Rough per-adapter path signature — good enough for a one-off fix-up.
    hints: list[tuple[str, str]] = [
        ("claude_code", ".claude/projects/"),
        ("codex_cli",   ".codex/sessions/"),
        ("copilot-chat", "workspaceStorage"),
        ("copilot-cli",  ".copilot/"),
        ("cursor_ide",   "Cursor/"),
        ("gemini_cli",   ".gemini/"),
        ("obsidian",     "Obsidian"),
        ("opencode",     "opencode/"),
        ("chatgpt",      "conversations.json"),
        # #493: jira / meeting / pdf hints removed — no concrete
        # adapters ship for them. If they're added back later, the
        # adapter author can add their own LEGACY_PATH_HINT. See
        # docs/UPGRADING.md for the original removal note.
    ]
    known_names = set(adapter_names)
    for k, v in raw.items():
        if not isinstance(k, str):
            continue
        # G-03 (#289): preserve observability metadata (``_meta``,
        # ``_counters``) and any future underscore-prefixed system
        # keys through migration. These hold dicts, not mtimes.
        if k.startswith("_"):
            out[k] = v  # type: ignore[assignment]
            continue
        parsed_v = mtime_from_state(v)
        if parsed_v is None:
            continue
        if "::" in k:
            # ``cursor`` → ``cursor_ide`` registry rename: rewrite portable
            # keys so Composer threads are not re-converted as new sessions.
            if k.startswith("cursor::") and "cursor_ide" in known_names:
                new_k = "cursor_ide::" + k[len("cursor::"):]
                if new_k not in out:
                    out[new_k] = parsed_v
                    migrated += 1
                continue
            out[k] = parsed_v
            continue
        # Legacy absolute-path key. Try to infer the adapter from the path.
        inferred: str | None = None
        for name, token in hints:
            if name in known_names and token in k:
                inferred = name
                break
        if inferred is None:
            # Preserve the raw key rather than dropping the entry — the
            # next sync will either pass-through or re-migrate it.
            out[k] = parsed_v
            continue
        try:
            rel = Path(k).relative_to(Path.home()).as_posix()
        except (ValueError, OSError):
            rel = k
        out[f"{inferred}::{rel}"] = parsed_v
        migrated += 1
    return out, migrated


def load_state(
    path: Path, adapter_names: Iterable[str] | None = None, *, persist: bool = True
) -> dict[str, Any]:
    """Load ``.llmwiki-state.json`` and migrate legacy absolute-path keys.

    Older state files used absolute paths as keys (``/Users/…/foo.jsonl``).
    On first load under the new schema we rewrite those keys in place to
    ``<adapter>::<relpath>`` so subsequent runs are portable across
    machines.  Keys we can't confidently re-map are kept verbatim so no
    session is accidentally re-processed.  ``persist=False`` (dry runs)
    migrates in memory only.
    """
    raw_from_disk: dict[str, Any] = {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        payload = {}
    if isinstance(payload, dict):
        if isinstance(payload.get("sync"), dict):
            raw_from_disk = payload.get("sync", {}).get("files", {}) or {}
        else:
            # Legacy flat state file (_meta/_counters + per-file keys).
            raw_from_disk = payload
    if not raw_from_disk:
        raw_from_disk = _read_unified_state(path).get("sync", {}).get("files", {})
    if not isinstance(raw_from_disk, dict):
        return {}
    names = list(adapter_names or REGISTRY.keys())
    migrated, count = _migrate_legacy_state(raw_from_disk, names)
    if count and persist:
        # Persist the migration so the next load is a pure pass-through.
        try:
            save_state(path, migrated)
        except OSError:
            pass
    return migrated


def save_state(path: Path, state: dict[str, Any]) -> None:
    # #426 (post-final-review): values are heterogeneous. Per-file
    # entries are floats (mtime) in memory; on disk they are ISO-8601
    # strings under sync.files. `_meta` / `_counters` go to sync.meta /
    # sync.counters when present.
    def _mut(s: dict[str, Any]) -> dict[str, Any]:
        sync = s.setdefault("sync", {})
        files: dict[str, str] = {}
        for k, v in state.items():
            if not isinstance(k, str):
                continue
            if k == "_meta" and isinstance(v, dict):
                sync["meta"] = v
                continue
            if k == "_counters" and isinstance(v, dict):
                sync["counters"] = v
                continue
            if k.startswith("_"):
                continue
            parsed = mtime_from_state(v)
            if parsed is None:
                continue
            files[k] = mtime_to_iso(parsed)
        sync["files"] = files
        return s
    _update_unified_state(_mut, path)


def _restore_stamp(state: dict[str, Any], key: str, stamp: Any) -> None:
    """Put back a stamp a forced run dropped for a session it then left alone."""
    if stamp is not None:
        state[key] = stamp


def _stored_reader_version(record: Any) -> int:
    """``reader_version`` of a ``sync.adapters`` record; 1 when missing or invalid."""
    version = record.get("reader_version") if isinstance(record, dict) else None
    return version if type(version) is int and version > 1 else 1


def _drop_outdated_stamps(
    state: dict[str, Any], selected: Iterable[type], stored_records: Mapping[str, Any]
) -> None:
    """Forget stamps written by an earlier reader version of a selected adapter.

    An earlier reader may have stamped files it could not import, so its stamps
    do not prove a session is done (see ``BaseAdapter.reader_version``).
    """
    for cls in selected:
        if _stored_reader_version(stored_records.get(cls.name)) < getattr(cls, "reader_version", 1):
            prefix = f"{cls.name}::"
            for key in [k for k in state if k.startswith(prefix)]:
                del state[key]


def _utc_iso(moment: datetime) -> str:
    """ISO-8601 UTC second string, the format sync state stores."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


#: Longest store-listing error kept in ``sync.adapters[*].error``. The whole
#: state is inlined into the site's ``llmwiki-state.js``, so a long traceback
#: message is clipped; Home only needs enough to name the failure.
STORE_ERROR_MAX = 300


def _newest_stamp(state: Mapping[str, Any], adapter_name: str) -> str:
    """Newest ``sync.files`` stamp of one adapter, as an ISO string; ``""`` when none.

    Seeds ``last_import`` for an adapter's first freshness record (#422): its
    sessions were imported before freshness was recorded, so the newest source
    sync already handled is the closest known import time.
    """
    prefix = f"{adapter_name}::"
    stamps = [
        parsed for key, value in state.items()
        if isinstance(key, str) and key.startswith(prefix)
        and (parsed := mtime_from_state(value)) is not None
    ]
    return _utc_iso(datetime.fromtimestamp(max(stamps), UTC)) if stamps else ""


def _freshness_record(
    adapter_name: str,
    *,
    converted: int,
    failed: int,
    refs: list[Any],
    error: str = "",
    history_import: str = "",
    skipped: str = "",
    reader_version: int = 1,
) -> dict[str, Any]:
    """One adapter's ``sync.adapters`` record for this run (#422).

    ``last_import`` / ``newest_source`` are ``""`` when this run has none;
    ``save_sync_meta`` carries the stored values over. ``label`` is the Home
    display label, so the Pipeline state row can find its records. ``error``
    is set only when the store could not be listed. ``history_import`` is the
    adapter's newest ``sync.files`` stamp, a lower bound for ``last_import``;
    ``save_sync_meta`` consumes it. ``skipped`` is set when a
    full sync did not run the adapter (``disabled`` / ``no_store``).
    ``reader_version`` is stored only above 1; pass it only for an adapter this
    run selected, since it says no older stamps are left.
    """
    checked_at = _utc_iso(datetime.now(UTC))
    newest = max((ref.mtime for ref in refs), default=None)
    record: dict[str, Any] = {
        "label": adapter_label(adapter_name)[0],
        "last_checked": checked_at,
        "last_import": checked_at if converted else "",
        "newest_source": _utc_iso(datetime.fromtimestamp(newest, UTC)) if newest is not None else "",
        "candidates": len(refs),
        "failed": failed,
    }
    if error:
        record["error"] = error
    if history_import:
        record["history_import"] = history_import
    if skipped:
        record["skipped"] = skipped
    if reader_version > 1:
        record["reader_version"] = reader_version
    return record


#: Quarantine reason and stderr text for a source that loaded but yielded no
#: conversation (and its adapter did not vouch it is empty). One string so the
#: quarantine, the Home Sync problem, and the doctor heal catalog agree.
UNREADABLE_REASON = "no readable conversation (store format may have changed)"


def _is_nonempty_file(path: Path) -> bool:
    """True when ``path`` is a regular file with at least one byte."""
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def save_sync_meta(
    path: Path,
    *,
    meta: dict[str, Any],
    counters: dict[str, Any],
    adapters: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Persist this run's ``sync.meta`` / ``sync.counters`` and merge ``sync.adapters``.

    ``adapters`` maps an adapter name to this run's freshness record (#422).
    Records merge per adapter, so an ``--adapter X`` run leaves the others
    alone; an empty ``last_import`` / ``newest_source`` or an absent
    ``reader_version`` keeps the stored value,
    and ``last_import`` is raised to the record's ``history_import`` when newer.
    """
    def _mut(s: dict[str, Any]) -> dict[str, Any]:
        sync = s.setdefault("sync", {})
        sync["meta"] = meta
        sync["counters"] = counters
        if adapters:
            stored_all = sync.get("adapters")
            merged = dict(stored_all) if isinstance(stored_all, dict) else {}
            for name, record in adapters.items():
                prev = merged.get(name)
                prev = prev if isinstance(prev, dict) else {}
                row = dict(record)
                history_import = str(row.pop("history_import", "") or "")
                for carried in ("last_import", "newest_source"):
                    if not row.get(carried):
                        row[carried] = str(prev.get(carried) or "")
                # The newest source sync already handled bounds the last import
                # from below, so imports by older llmwiki code still count.
                row["last_import"] = max(row["last_import"], history_import)
                stored_version = _stored_reader_version(prev)
                if stored_version > 1:
                    row.setdefault("reader_version", stored_version)
                merged[name] = row
            sync["adapters"] = merged
        return s
    _update_unified_state(_mut, path)


# ─── .llmwikiignore ───────────────────────────────────────────────────────


class IgnoreMatcher:
    """Gitignore-style pattern matcher for `.llmwikiignore`.

    Patterns are read from one file (typically `.llmwikiignore` at the repo
    root). Each non-empty, non-comment line is a pattern. A pattern is matched
    against the project slug, the session filename, and the `<project>/<name>`
    composite.

    Supports:
      - `#` for line comments
      - `!pattern` for negation (a negated pattern re-includes a previously
        excluded match)
      - `*`, `?`, `[abc]` glob metacharacters via fnmatch
      - `**` matches any number of path segments (any substring)
      - Trailing `/` marks a pattern as directory-only (matches project slugs)
    """

    def __init__(self, patterns: list[str]):
        # Each entry is (glob_pattern, is_negation, dir_only)
        self._rules: list[tuple[str, bool, bool]] = []
        for raw in patterns:
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            negate = raw.startswith("!")
            if negate:
                raw = raw[1:]
            dir_only = raw.endswith("/")
            if dir_only:
                raw = raw[:-1]
            self._rules.append((raw, negate, dir_only))

    @classmethod
    def from_file(cls, path: Path) -> IgnoreMatcher:
        if not path.exists():
            return cls([])
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            # #py-l2 (#600): silent fallback to empty was hiding real
            # permission / IO problems from operators. Print a warning
            # to stderr so the failure is visible without breaking
            # callers that expect a usable IgnoreMatcher.
            print(
                f"warning: could not read {path}: {e}; treating as no-ignores",
                file=sys.stderr,
            )
            return cls([])
        return cls(text.splitlines())

    @staticmethod
    def _match_one(pattern: str, target: str) -> bool:
        """Match a single pattern against a target string.

        We emulate gitignore-ish behaviour with stdlib fnmatch, extended to
        handle `**` by translating it to `*` and also matching the pattern
        against any path suffix.

        #py-m11 (#597): fnmatch was imported per-call. The module is in
        the stdlib (no actual disk hit), but the resolution still costs
        a few microseconds × thousands of calls during a sync. Hoisted
        to a module-level alias.
        """
        # Use the module-level _fnmatch alias hoisted below.
        fnmatch = _fnmatch

        # Normalize path separators
        target = target.replace("\\", "/")
        pattern_norm = pattern.replace("\\", "/")
        # `**` means "any number of path segments" — collapse to `*` for fnmatch
        fn_pattern = pattern_norm.replace("**", "*")
        if fnmatch.fnmatch(target, fn_pattern):
            return True
        # Also allow matching against any suffix of the target so `foo/*.md`
        # matches `raw/sessions/foo/bar.md`.
        parts = target.split("/")
        for i in range(len(parts)):
            suffix = "/".join(parts[i:])
            if fnmatch.fnmatch(suffix, fn_pattern):
                return True
        # And bare basename match so `*.tmp` matches any file named *.tmp
        base = parts[-1] if parts else target
        if fnmatch.fnmatch(base, fn_pattern):
            return True
        return False

    def is_ignored(self, *, project: str, filename: str) -> bool:
        """Return True if the (project, filename) pair should be skipped.

        The composite path `<project>/<filename>` is matched too so patterns
        like `confidential-client/` or `ai-newsletter/2026-04-04-*` work.
        """
        composite = f"{project}/{filename}"
        ignored = False
        for pattern, negate, dir_only in self._rules:
            targets: list[str] = [composite, filename, project]
            matched = any(self._match_one(pattern, t) for t in targets)
            if not matched:
                continue
            if dir_only and not self._match_one(pattern, project):
                # Directory-only rule but the match came from the filename —
                # skip this rule.
                continue
            ignored = not negate
        return ignored

    def __bool__(self) -> bool:
        return bool(self._rules)

    def __len__(self) -> int:
        return len(self._rules)


# ─── parsing ───────────────────────────────────────────────────────────────

def parse_jsonl(path: Path) -> list[dict[str, Any]]:
    """Parse a JSONL transcript into a list of dict records.

    #487: any OSError opening or reading the file is **re-raised** so
    the caller in ``convert_all`` can route the failure through the
    same ``_quarantine_add`` + 'errored' bucket as every other I/O
    failure. The previous ``except OSError: pass`` swallowed
    permission errors silently, leaving the affected file invisible
    to ``llmwiki sync --status`` and the quarantine — operators saw
    a session counted as 'filtered' (zero records) rather than
    'errored' (something went wrong, look at it).

    Per-line ``json.JSONDecodeError`` is still caught and skipped:
    JSONL allows partial writes from a still-running session, and a
    single bad line shouldn't abandon the whole file. Only
    file-level I/O failures bubble up.
    """
    # #sec-8 (#552): size guards. A maliciously-large or runaway
    # transcript could blow up memory or stall the parser. Per-line cap
    # rejects pathologically long lines (a 200MB single-line JSON);
    # per-file cap caps total bytes consumed even if every line is fine.
    # Numbers chosen well above the largest legitimate Claude session
    # observed in the wild (≈4 MB / 800 KB per line).
    PER_LINE_BYTE_CAP = 16 * 1024 * 1024     # 16 MB / line
    PER_FILE_BYTE_CAP = 256 * 1024 * 1024    # 256 MB / file
    out: list[dict[str, Any]] = []
    consumed = 0
    # ``errors="replace"`` lets us survive the occasional corrupt byte in a
    # session transcript (e.g. a truncated UTF-8 sequence from a killed
    # tool). Before the fix a single bad byte would abort the whole sync.
    with path.open(encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            line_bytes = len(line.encode("utf-8", errors="replace"))
            consumed += line_bytes
            if line_bytes > PER_LINE_BYTE_CAP:
                # Skip — but keep walking. A single 30 MB line is
                # almost certainly noise; one bad line shouldn't
                # abandon the rest of the file.
                continue
            if consumed > PER_FILE_BYTE_CAP:
                # Stop here — return what we've accumulated so far so
                # callers still get partial data instead of nothing.
                print(
                    f"warning: {path} exceeded {PER_FILE_BYTE_CAP // (1024*1024)}MB cap; "
                    f"truncating after {line_no} lines",
                    file=sys.stderr,
                )
                break
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            # Only keep dict-shaped records. JSONL files occasionally
            # contain stray scalars (e.g. numbers, strings) from partial
            # writes, which used to crash downstream filter_records.
            if isinstance(rec, dict):
                out.append(rec)
    return out


def filter_records(records: list[dict[str, Any]], drop_types: list[str]) -> list[dict[str, Any]]:
    drop = set(drop_types)
    return [r for r in records if r.get("type") not in drop]


# #8 / #180: headless detection lives on each adapter
# (``BaseAdapter.is_headless_session``). Claude's historical
# ``entrypoint`` / ``promptSource`` rule is on ``ClaudeCodeAdapter``;
# ``is_headless_session`` below wraps it for tests and legacy callers.
#
# Throwaway temp roots. e2e test runs, scratch git-worktrees, and /tmp
# experiments each spawn a one-off ephemeral "project" that floods the
# projects index. Cover both the bare macOS/Linux temp roots and their
# /private/* aliases (macOS resolves /tmp → /private/tmp).
_TEMP_CWD_PREFIXES = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")
_TEMP_CWD_EXACT = frozenset({"/tmp", "/private/tmp"})


def is_headless_session(records: list[dict[str, Any]]) -> bool:
    """Claude Code headless rule (module-level for tests / legacy callers).

    Prefer ``adapter.is_headless_session`` in ``convert_all`` (#180). This
    wrapper preserves the historical Claude ``entrypoint`` / ``promptSource``
    behaviour for unit tests and for ``render_session_markdown`` when no
    adapter-computed flag is passed.
    """
    from llmwiki.adapters.claude_code import ClaudeCodeAdapter  # noqa: PLC0415

    return ClaudeCodeAdapter().is_headless_session(records)


def is_temp_cwd_session(records: list[dict[str, Any]]) -> bool:
    """True if the session's cwd lives under a throwaway temp root."""
    cwd = first_field(records, "cwd")
    if not cwd:
        return False
    return cwd in _TEMP_CWD_EXACT or cwd.startswith(_TEMP_CWD_PREFIXES)


def parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def latest_record_time(records: list[dict[str, Any]]) -> datetime | None:
    latest: datetime | None = None
    for r in records:
        t = parse_iso(r.get("timestamp"))
        if t and (latest is None or t > latest):
            latest = t
    return latest


def first_record_time(records: list[dict[str, Any]]) -> datetime | None:
    earliest: datetime | None = None
    for r in records:
        t = parse_iso(r.get("timestamp"))
        if t and (earliest is None or t < earliest):
            earliest = t
    return earliest


def first_field(records: list[dict[str, Any]], field: str, default: str = "") -> str:
    for r in records:
        v = r.get(field)
        if v:
            return str(v)
    return default


def most_common_model(records: list[dict[str, Any]]) -> str:
    counts: dict[str, int] = {}
    for r in records:
        if r.get("type") != "assistant":
            continue
        m = r.get("message", {}).get("model")
        if m:
            counts[m] = counts.get(m, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else ""


# ─── redaction + truncation ────────────────────────────────────────────────

# #416 + #484: default token shapes redacted out of every session
# transcript regardless of user config. CLAUDE.md security model
# promises redaction "before anything hits disk" — these patterns
# close the gap left by relying on user-provided `extra_patterns`.
#
# Original (#416):
# - GitHub PATs: `ghp_*` (classic), `gho_*` (OAuth), `ghs_*`
#   (server-to-server), `ghu_*` (user-to-server), `github_pat_*`
#   (fine-grained)
# - AWS access key IDs: `AKIA*` (20 chars total)
# - Slack tokens: `xoxb-*`, `xoxp-*`, `xoxa-*`, `xoxr-*`, `xoxs-*`
#
# Extended (#484) — added the patterns developers most commonly
# paste into Claude sessions ("here's my .env, why isn't
# auth working?"). Anything below this comment is one PEM-encoded
# / one prefix-shaped paste away from being committed to raw/ and
# served at the public GitHub Pages URL by the pages.yml workflow:
#
# - Anthropic API keys: `sk-ant-api03-*` (and any future variant)
# - OpenAI keys: classic `sk-*`, project keys `sk-proj-*`,
#   service-account keys `sk-svcacct-*`
# - Google API keys: `AIza[A-Za-z0-9_-]{35}`
# - Stripe live keys: `sk_live_*`, `pk_live_*` (publishable too —
#   leak associates the project with you even if revoked)
# - npm tokens: `npm_[A-Za-z0-9]{36}`
# - JWT structure: `eyJ...eyJ...sig` (loose 3-segment shape)
# - PEM private keys: full BEGIN/END envelope
#
# These run AFTER user `extra_patterns` so users can override.
_DEFAULT_TOKEN_PATTERNS = [
    # GitHub
    re.compile(r"\bghp_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgho_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bghs_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bghu_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    # AWS
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    # Slack
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    # #484: Anthropic API keys
    re.compile(r"\bsk-ant-api[0-9]{2}-[A-Za-z0-9_-]{20,}\b"),
    # #484: OpenAI keys (project + service-account variants must come
    # BEFORE the generic `sk-` rule below so they match more specifically).
    re.compile(r"\bsk-proj-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bsk-svcacct-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    # #484: Google API keys (39 chars total: AIza + 35)
    re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b"),
    # #484: Stripe live + restricted keys (test keys `sk_test_*` are
    # intentionally not redacted — they're meant to ship in code).
    re.compile(r"\bsk_live_[0-9a-zA-Z]{24,}\b"),
    re.compile(r"\bpk_live_[0-9a-zA-Z]{24,}\b"),
    re.compile(r"\brk_live_[0-9a-zA-Z]{24,}\b"),
    # #484: npm registry tokens
    re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"),
    # #484: JWT shape — 3 base64url segments separated by `.`. Loose
    # enough to catch most JWTs without false-positiving on every dotted
    # token. Header MUST start `eyJ` (`{"`) which is the canonical JWT
    # opening; payload likewise.
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    # #484: PEM-encoded private keys. Multi-line via `re.DOTALL`.
    re.compile(
        r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY-----"
        r".*?"
        r"-----END (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY-----",
        re.DOTALL,
    ),
]


# Regex fragments naming every shape where a home-directory username may
# legally sit — macOS / Linux / Windows / WSL / Cygwin (#416, #485). They are
# NOT path guesses: convert stores the absolute ``cwd`` from the transcript
# and redaction only rewrites the *username segment* inside these shapes
# (``/home/<you>/…`` → ``/home/USER/…``) when ``redaction.redact_username``
# is on, so raw/ can be shared. The ``migrate raw-redaction`` /
# ``raw-unredaction`` repairs rewrite the same shapes in either direction. The site
# build reuses the same allowlist to find the head of a stored path it should
# display against the local root.
HOME_PATH_PREFIXES = (
    r"/Users/",
    r"/home/",
    r"C:\\Users\\",
    r"C:/Users/",
    r"/mnt/[a-z]/Users/",
    r"[A-Za-z]:\\Users\\",
    r"[A-Za-z]:/Users/",
    r"/cygdrive/[a-z]/Users/",
    r"\\\\\?\\[A-Za-z]:\\Users\\",
    r"\\\\wsl\.localhost\\[A-Za-z0-9_-]+\\home\\",
    r"\\\\wsl\$\\[A-Za-z0-9_-]+\\home\\",
)

# #56: agent session stores flatten absolute paths into one segment
# (``/Users/alice/code/x`` → ``-Users-alice-code-x``). Redacting only the
# leading ``/Users/<u>/`` left the real name in the encoded segment —
# cosmetic privacy. Same allowlist idea, dash-encoded.
ENCODED_PATH_PREFIXES = (
    r"-Users-",
    r"-home-",
)


class Redactor:
    def __init__(self, config: dict[str, Any]):
        red = config.get("redaction", {})
        # #253: loaded configs default this to False (DEFAULT_CONFIG); a
        # hand-built dict without the key keeps redacting usernames.
        self.redact_username = bool(red.get("redact_username", True))
        self.real_user = red.get("real_username", "")
        self.repl_user = red.get("replacement_username", "USER")
        # #py-l6 (#604): one bad user-supplied pattern used to abort
        # construction of the entire Redactor — leaving sync running
        # with NO redaction at all (worse than partial redaction).
        # Compile each pattern individually; warn on the bad ones, keep
        # the good ones. Default token patterns + username redaction
        # still run regardless.
        self.patterns = []
        for p in red.get("extra_patterns", []):
            try:
                self.patterns.append(re.compile(p))
            except re.error as e:
                print(
                    f"warning: invalid redaction pattern {p!r} skipped: {e}",
                    file=sys.stderr,
                )

    def __call__(self, text: str) -> str:
        if not text:
            return text
        if self.redact_username and self.real_user:
            text = self._redact_username(text)
        for pat in self.patterns:
            text = pat.sub("<REDACTED>", text)
        # #416: default token redaction runs unconditionally so users
        # never accidentally publish credentials by forgetting to
        # configure `extra_patterns`.
        for pat in _DEFAULT_TOKEN_PATTERNS:
            text = pat.sub("<REDACTED>", text)
        return text

    def _redact_username(self, text: str) -> str:
        """Replace the real username in home-directory paths.

        #416: covers macOS (`/Users/<u>`), Linux (`/home/<u>`), Windows
        (`C:\\Users\\<u>` plus mixed-separator variants users hit when
        copy-pasting between shells), and WSL (`/mnt/c/Users/<u>`).

        #485: extended to cover Windows non-C drives (`D:\\Users\\`,
        `E:\\Users\\`, every drive letter), Cygwin
        (`/cygdrive/<letter>/Users/<u>`), Windows extended-length
        prefix (`\\\\?\\C:\\Users\\<u>`), and WSL UNC
        (`\\\\wsl.localhost\\<distro>\\home\\<u>`,
        `\\\\wsl$\\<distro>\\home\\<u>`). All variants users hit in
        the wild on a multi-drive Windows box or a Cygwin/WSL
        environment.

        #56: also rewrites dash-encoded segments
        (``-Users-<u>-…``, ``-home-<u>-…``) used under
        ``~/.claude/projects/`` and similar agent stores.

        Username can contain hyphens, underscores, and unicode.
        """
        return _substitute_path_username(
            text, from_user=self.real_user, to_user=self.repl_user
        )


def _substitute_path_username(text: str, *, from_user: str, to_user: str) -> str:
    """Rewrite ``from_user`` → ``to_user`` in home-path and encoded shapes (#36, #56)."""
    if not text or not from_user or from_user == to_user:
        return text
    u = re.escape(from_user)
    # Home-dir shapes: prefix + user + path boundary.
    home = re.compile(
        r"(?P<prefix>" + "|".join(HOME_PATH_PREFIXES) + r")"
        + r"(?P<user>" + u + r")"
        + r"(?=$|[/\\])"
    )
    # Encoded shapes: ``-Users-alice-code-x`` — user ends at next ``-``
    # or end of segment (``/``, ``\``, whitespace, end).
    encoded = re.compile(
        r"(?P<prefix>" + "|".join(ENCODED_PATH_PREFIXES) + r")"
        + r"(?P<user>" + u + r")"
        + r"(?=$|[-/\\\s])"
    )
    text = home.sub(lambda m: m.group("prefix") + to_user, text)
    return encoded.sub(lambda m: m.group("prefix") + to_user, text)


def _close_open_fence(text: str) -> str:
    """If ``text`` contains an unclosed code fence, append the matching
    close so downstream markdown parsers don't swallow the rest of the
    page as one giant code block.

    #72 — truncated tool results used to eat everything below them.
    #419 — track ``\\`\\`\\``` and ``~~~`` independently. Markdown allows
    both fence styles; some pretty-printers and Quarto-flavoured docs
    use ``~~~``. Counting them together lets one style mask the other's
    open count and the wrong fence type ends up appended.

    Counts only lines whose first non-whitespace characters are triple
    backticks or triple tildes (real fences, not inline code).
    """
    # #py-m9 (#595): short-circuit on prose with no fences. The full
    # splitlines + lstrip walk is O(n) on every page; pages without any
    # fence at all (lots of them — quotes, summaries, frontmatter-only
    # snippets) get the fast `in` check instead. Both `\`\`\`` and `~~~`
    # must be absent for the early-out to be safe.
    if "```" not in text and "~~~" not in text:
        return text
    backtick_count = 0
    tilde_count = 0
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```"):
            backtick_count += 1
        elif stripped.startswith("~~~"):
            tilde_count += 1
    suffix = ""
    if backtick_count % 2 == 1:
        suffix += "\n```"
    if tilde_count % 2 == 1:
        suffix += "\n~~~"
    return text + suffix if suffix else text


def truncate_chars(text: str, max_chars: int) -> str:
    # max_chars <= 0 means "no limit" — used for verbatim capture (e.g.
    # setting truncation.user_prompt_chars: 0 keeps user prompts byte-exact;
    # redaction still applies). Without this, max_chars=0 truncated to "".
    if max_chars <= 0:
        return text
    if not text or len(text) <= max_chars:
        return text
    kept = _close_open_fence(text[:max_chars])
    return kept + f"\n…(truncated, {len(text) - max_chars} more chars)"


def truncate_lines(text: str, max_lines: int) -> str:
    if not text:
        return text
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    kept = _close_open_fence("\n".join(lines[:max_lines]))
    return kept + f"\n…(truncated, {len(lines) - max_lines} more lines)"


# ─── record classification ─────────────────────────────────────────────────

def is_real_user_prompt(record: dict[str, Any]) -> bool:
    if record.get("type") != "user":
        return False
    return isinstance(record.get("message", {}).get("content"), str)


def is_tool_result_delivery(record: dict[str, Any]) -> bool:
    if record.get("type") != "user":
        return False
    content = record.get("message", {}).get("content")
    if not isinstance(content, list):
        return False
    return any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


def count_user_messages(records: list[dict[str, Any]]) -> int:
    return sum(1 for r in records if is_real_user_prompt(r))


def count_tool_calls(records: list[dict[str, Any]]) -> int:
    n = 0
    for r in records:
        if r.get("type") != "assistant":
            continue
        for b in r.get("message", {}).get("content", []) or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                n += 1
    return n


def is_empty_session(records: list[dict[str, Any]]) -> bool:
    """True when the transcript has no user message and no tool call (#188).

    Requires **both** counts to be zero. A one-shot user question with no
    tools, or a tool-only agent continuation, stays eligible.
    """
    return count_user_messages(records) == 0 and count_tool_calls(records) == 0


_MCP_TOOL_WRAPPERS = frozenset({"CallMcpTool", "GetMcpTools"})


def tool_use_recorded_names(block: dict[str, Any]) -> list[str]:
    """Return tool names to record for a ``tool_use`` block.

    Cursor-style MCP wrappers (``CallMcpTool``, ``GetMcpTools``) expand to
    both the wrapper name and ``mcp__{server}__{tool}`` when ``input`` carries
    ``server`` plus ``toolName`` / ``tool`` / ``tool_name``. Missing pieces
    leave the wrapper name only — never invent a canonical MCP name.
    """
    name = block.get("name") or "Unknown"
    if name not in _MCP_TOOL_WRAPPERS:
        return [name]
    inp = block.get("input") or {}
    if not isinstance(inp, dict):
        return [name]
    server = inp.get("server")
    tool = inp.get("toolName") or inp.get("tool") or inp.get("tool_name")
    if not server or not tool:
        return [name]
    server_s = str(server).strip()
    tool_s = str(tool).strip()
    if not server_s or not tool_s:
        return [name]
    return [name, f"mcp__{server_s}__{tool_s}"]


def extract_tools_used(records: list[dict[str, Any]]) -> list[str]:
    seen: dict[str, None] = {}
    for r in records:
        if r.get("type") != "assistant":
            continue
        for b in r.get("message", {}).get("content", []) or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                for tool_name in tool_use_recorded_names(b):
                    seen.setdefault(tool_name, None)
    return list(seen.keys())


# ─── v0.8 session metrics (#63) ───────────────────────────────────────────
# Structured per-session metrics emitted into frontmatter as JSON inline
# values. The build step and the v0.8 visualization modules (#64/#65/#66)
# consume these without having to re-parse the raw .jsonl. Keep all helpers
# stdlib-only and tolerant of missing fields.


def compute_tool_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    """Return a {tool_name: count} mapping across all assistant tool_use blocks."""
    counts: dict[str, int] = {}
    for r in records:
        if r.get("type") != "assistant":
            continue
        for b in r.get("message", {}).get("content", []) or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                for name in tool_use_recorded_names(b):
                    counts[name] = counts.get(name, 0) + 1
    # Return with stable ordering (by count desc then name) so the rendered
    # frontmatter is byte-identical across runs.
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def compute_token_totals(records: list[dict[str, Any]]) -> dict[str, int]:
    """Sum input / cache_creation / cache_read / output tokens across API calls.

    Claude Code writes one assistant record per content block, each repeating
    the call's usage. Records sharing a ``requestId`` (else a ``message.id``)
    are one call, counted once with its largest usage; a record with neither
    counts on its own. Missing fields contribute 0.
    """
    calls: dict[tuple[str, str | int], dict[str, int]] = {}
    for i, r in enumerate(records):
        if r.get("type") != "assistant":
            continue
        message = r.get("message")
        if not isinstance(message, dict):
            continue
        usage = message.get("usage")
        if not isinstance(usage, dict):
            continue
        buckets = {
            "input": int(usage.get("input_tokens") or 0),
            "cache_creation": int(usage.get("cache_creation_input_tokens") or 0),
            "cache_read": int(usage.get("cache_read_input_tokens") or 0),
            "output": int(usage.get("output_tokens") or 0),
        }
        request_id = r.get("requestId")
        message_id = message.get("id")
        key: tuple[str, str | int]
        if isinstance(request_id, str) and request_id:
            key = ("request", request_id)
        elif isinstance(message_id, str) and message_id:
            key = ("message", message_id)
        else:
            key = ("record", i)
        kept = calls.get(key)
        if kept is None or sum(buckets.values()) > sum(kept.values()):
            calls[key] = buckets
    totals = {"input": 0, "cache_creation": 0, "cache_read": 0, "output": 0}
    for buckets in calls.values():
        for name, value in buckets.items():
            totals[name] += value
    return totals


def _vault_root_from_sessions_out(out_dir: Path) -> Path:
    """Resolve vault root when ``out_dir`` is ``<vault>/raw/sessions``."""
    parent = out_dir.parent
    if out_dir.name == "sessions" and parent.name == "raw":
        return parent.parent
    return out_dir.parent


def _session_key_from_records(records: list[dict[str, Any]], path: Path) -> str:
    sid = first_field(records, "sessionId")
    if sid:
        return str(sid).strip()
    return path.stem


def _token_totals_nonempty(totals: Mapping[str, int]) -> bool:
    return any(int(totals.get(k) or 0) != 0 for k in ("input", "cache_creation", "cache_read", "output"))


def _upsert_session_tokens_from_convert(
    vault: Path,
    site_dir: Path | None,
    *,
    records: list[dict[str, Any]],
    path: Path,
    agent: str,
    mtime: float,
    in_raw: bool,
    metrics_only: bool,
    ended: datetime | None = None,
    dry_run: bool,
) -> None:
    """RMW ``usage/session-tokens.json`` after convert discovers token totals."""
    if dry_run:
        return
    totals = compute_token_totals(records)
    # No LLM usage → do not upsert zeros into coverage ``known`` (#323 / #325).
    if not _token_totals_nonempty(totals):
        return
    last = ended or latest_record_time(records) or first_record_time(records) or datetime.now(UTC)
    last_activity = last.isoformat() if isinstance(last, datetime) else str(last)
    changed = upsert_session_tokens(
        vault,
        session_key=_session_key_from_records(records, path),
        agent=agent,
        totals=totals,
        fingerprint=mtime_to_iso(mtime),
        last_activity=last_activity,
        in_raw=in_raw,
        metrics_only=metrics_only,
    )
    if changed and site_dir is not None and site_dir.is_dir():
        emit_session_tokens_sidecar(vault, site_dir)


def compute_turn_count(records: list[dict[str, Any]]) -> int:
    """Number of user→assistant turn pairs (equivalent to real user prompts)."""
    return count_user_messages(records)


def compute_hour_buckets(records: list[dict[str, Any]]) -> dict[str, int]:
    """Return {"YYYY-MM-DDTHH": count} keyed by UTC hour-of-activity.

    Sparse — only hours with at least one record. Used by the v0.8 activity
    heatmap (#64) to size per-day dots without reading the raw jsonl.
    """
    buckets: dict[str, int] = {}
    for r in records:
        ts = parse_iso(r.get("timestamp"))
        if ts is None:
            continue
        ts_utc = ts.astimezone(UTC) if ts.tzinfo else ts
        key = ts_utc.strftime("%Y-%m-%dT%H")
        buckets[key] = buckets.get(key, 0) + 1
    # Sorted chronologically for stable frontmatter output.
    return dict(sorted(buckets.items()))


def compute_duration_seconds(records: list[dict[str, Any]]) -> int:
    """Total elapsed session time in whole seconds (last_ts - first_ts)."""
    first = first_record_time(records)
    last = latest_record_time(records)
    if first is None or last is None:
        return 0
    delta = last - first
    return max(0, int(delta.total_seconds()))


# ─── tool-use rendering ────────────────────────────────────────────────────


def _coerce_int(value: Any) -> int | None:
    """Return ``value`` as an ``int`` or ``None`` for unparseable input.

    G-05 (#291): sub-agent transcripts occasionally ship tool arguments
    as strings (``{"offset": "123"}``) or floats.  The old code assumed
    ints and crashed on concat.  This helper accepts:

    - ``int`` → returned as-is (``bool`` rejected — ``True + 0`` is a
      footgun we intentionally don't tolerate)
    - ``float`` → cast to ``int`` (drops the fractional part)
    - ``str`` → parsed if it's an integer literal; otherwise ``None``
    - anything else → ``None``
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        try:
            return int(value)
        except (OverflowError, ValueError):
            return None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            return int(s, 10)
        except ValueError:
            try:
                return int(float(s))
            except (OverflowError, ValueError):
                return None
    return None


def summarize_tool_use(block: dict[str, Any], redact: Redactor, config: dict[str, Any]) -> str:
    name = block.get("name", "Tool")
    raw_inp = block.get("input", {}) or {}
    # Cursor / odd tool records sometimes store ``input`` as a JSON string
    # (or other non-mapping). Never call ``.get`` / ``.keys`` on those.
    if not isinstance(raw_inp, dict):
        return f"`{name}` (inputs: {type(raw_inp).__name__})"
    inp = raw_inp
    trunc = config.get("truncation", {})

    if name == "Bash":
        cmd = inp.get("command", "") or ""
        first_line = cmd.splitlines()[0] if cmd else ""
        if len(cmd.splitlines()) > 1:
            first_line += " …"
        return f"`Bash`: `{redact(truncate_chars(first_line, 200))}`"

    if name == "Read":
        fp = inp.get("file_path", "")
        # G-05 (#291): coerce to int at the boundary. Sub-agent records sometimes
        # serialise numeric tool args as strings ("123"), and the old
        # ``(offset or 0) + (limit or 0)`` blew up with `TypeError: can only
        # concatenate str (not "int") to str` — silently dropping the whole
        # session (see agent-ace0e851c84aaba7c.jsonl). ``_coerce_int`` also
        # accepts None/bool/float and returns a default on anything else.
        offset = _coerce_int(inp.get("offset"))
        limit = _coerce_int(inp.get("limit"))
        rng = ""
        if offset is not None or limit is not None:
            start = offset if offset is not None else 1
            end: int | str
            if limit is not None:
                end = (offset or 0) + limit
            else:
                end = "?"
            rng = f" ({start}–{end})"
        return f"`Read`: `{redact(fp)}`{rng}"

    if name == "Write":
        fp = inp.get("file_path", "")
        content = inp.get("content", "") or ""
        preview = truncate_lines(content, trunc.get("write_content_preview_lines", 5))
        return (
            f"`Write`: `{redact(fp)}` ({len(content)} chars)\n\n"
            f"```\n{redact(preview)}\n```"
        )

    if name == "Edit":
        fp = inp.get("file_path", "")
        old = inp.get("old_string", "") or ""
        new = inp.get("new_string", "") or ""
        return f"`Edit`: `{redact(fp)}` (− {len(old)} chars / + {len(new)} chars)"

    if name == "Glob":
        pat = inp.get("pattern", "")
        path = inp.get("path", "")
        return f"`Glob`: `{redact(pat)}`" + (f" in `{redact(path)}`" if path else "")

    if name == "Grep":
        pat = inp.get("pattern", "")
        glob = inp.get("glob") or inp.get("path", "")
        return f"`Grep`: `{redact(pat)}`" + (f" in `{redact(glob)}`" if glob else "")

    if name == "TodoWrite":
        todos = inp.get("todos", []) or []
        return f"`TodoWrite`: {len(todos)} todos"

    if name == "WebFetch":
        return f"`WebFetch`: {redact(inp.get('url', ''))}"

    if name == "WebSearch":
        q = inp.get("query", "")
        return f"`WebSearch`: {redact(truncate_chars(q, 200))}"

    if name == "Task":
        desc = inp.get("description", "") or inp.get("subagent_type", "")
        return f"`Task`: {redact(truncate_chars(desc, 200))}"

    if name in _MCP_TOOL_WRAPPERS:
        server = inp.get("server")
        tool = inp.get("toolName") or inp.get("tool") or inp.get("tool_name")
        if server and tool:
            return (
                f"`{name}`: `{redact(str(server).strip())}` / "
                f"`{redact(str(tool).strip())}`"
            )

    if not isinstance(inp, dict):
        return f"`{name}` (inputs: {type(inp).__name__})"
    keys = ", ".join(str(k) for k in inp.keys())
    return f"`{name}` (inputs: {keys})"


def render_assistant_message(
    record: dict[str, Any],
    redact: Redactor,
    config: dict[str, Any],
) -> tuple[str, list[str]]:
    msg = record.get("message", {})
    content = msg.get("content", [])
    if not isinstance(content, list):
        return "", []
    text_parts: list[str] = []
    tools: list[str] = []
    drop_thinking = config.get("drop_thinking_blocks", True)
    max_chars = config.get("truncation", {}).get("assistant_text_chars", 8000)

    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "thinking":
            if drop_thinking:
                continue
            text_parts.append(f"_(thinking)_ {block.get('thinking', '')}")
        elif btype == "text":
            text_parts.append(block.get("text", ""))
        elif btype == "tool_use":
            tools.append(summarize_tool_use(block, redact, config))

    text = "\n\n".join(t for t in text_parts if t).strip()
    text = truncate_chars(redact(text), max_chars)
    return text, tools


def render_tool_results(
    record: dict[str, Any],
    redact: Redactor,
    config: dict[str, Any],
) -> list[str]:
    msg = record.get("message", {})
    content = msg.get("content", [])
    if not isinstance(content, list):
        return []
    out: list[str] = []
    max_chars = config.get("truncation", {}).get("tool_result_chars", 500)
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            continue
        c = block.get("content", "")
        if isinstance(c, list):
            parts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
            c = "\n".join(parts)
        marker = "ERROR" if block.get("is_error") else "ok"
        rendered = truncate_chars(redact(str(c).strip()), max_chars)
        out.append(f"  → result ({marker}): {rendered}" if rendered else f"  → result ({marker})")
    return out


# Claude Code embeds XML-like control envelopes in user-message content
# (slash commands, caveats, local-command stdout, background-task
# notifications). #229: strip/collapse these at convert time so
# description: and Conversation never show the raw tags as escaped prose
# on the static site.
_CLAUDE_CONTROL_TAGS = (
    "local-command-caveat",
    "command-name",
    "command-message",
    "command-args",
    "local-command-stdout",
    "local-command-stdin",
    "local-command-stderr",
    "task-notification",
)
_CLAUDE_CONTROL_BLOCK_RE = re.compile(
    r"<(" + "|".join(_CLAUDE_CONTROL_TAGS) + r")(?:\s[^>]*)?>"
    r"(.*?)"
    r"</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_CLAUDE_CONTROL_ORPHAN_RE = re.compile(
    r"</?(?:" + "|".join(_CLAUDE_CONTROL_TAGS) + r")(?:\s[^>]*)?/?>",
    re.IGNORECASE,
)
_SLASH_CMD_RE = re.compile(r"^/([A-Za-z][\w-]*)(?:\s+(.*))?$")
# Background-task "user" turns start with this banner; the three boilerplate
# lines that follow are fixed Claude wording, not human input.
_SYSTEM_NOTIFICATION_HEADER_RE = re.compile(
    r"\[SYSTEM NOTIFICATION[^\]]*\]",
    re.IGNORECASE,
)
_SYSTEM_NOTIFICATION_BOILERPLATE_RE = re.compile(
    r"(?:This is an automated background-task event[^\n]*\n?|"
    r"Do NOT interpret this as user acknowledgement[^\n]*\n?|"
    r"No human input has been received[^\n]*\n?)+",
    re.IGNORECASE,
)

# ─── #249 session description scoring (frozen after operator eval) ───
# Type band ≫ position ≫ length. Length uses min(len, 120) only.
# ARG_LONG_MIN: arg char count after `/cmd` — ≤ mid-low (config-like);
# > same high band as prose (so `/fix-bug xxxxx` beats later short prose).
# Tunables change only if a regression forces it.
ARG_LONG_MIN = 4
TYPE_BASE_BARE = 0
TYPE_BASE_SHORT_ARGS = 1_000
TYPE_BASE_HIGH = 10_000  # prose + slash + long args
POSITION_STEP = 200  # earlier user-prompt index → higher (position ≫ length)
LENGTH_WEIGHT = 1
DESC_MAX_CHARS = 120


def _description_candidate_has_alnum(text: str) -> bool:
    """True when ``text`` contains at least one Unicode alphanumeric character.

    Punctuation-only / whitespace-only strings (``-``, ``...``, ``???``, `` ``)
    are invalid description candidates (#249).
    """
    return any(c.isalnum() for c in text)


def _classify_description_candidate(line: str) -> int:
    """Return type-band base score for one candidate line (#249)."""
    m = _SLASH_CMD_RE.match(line.strip())
    if not m:
        return TYPE_BASE_HIGH
    args = (m.group(2) or "").strip()
    if not args:
        return TYPE_BASE_BARE
    if len(args) <= ARG_LONG_MIN:
        return TYPE_BASE_SHORT_ARGS
    return TYPE_BASE_HIGH


def _score_description_candidate(line: str, index: int) -> float:
    """type_base + position_bonus + length_bonus(min(len, 120))."""
    type_base = _classify_description_candidate(line)
    position_bonus = -index * POSITION_STEP
    length_bonus = LENGTH_WEIGHT * min(len(line), DESC_MAX_CHARS)
    return type_base + position_bonus + length_bonus


def _truncate_description(text: str, max_chars: int = DESC_MAX_CHARS) -> str:
    """Truncate display text at a word boundary with ``...``."""
    if not text or len(text) <= max_chars:
        return text
    cut = text.rfind(" ", 0, max_chars - 3)
    if cut < max_chars // 2:
        cut = max_chars - 3
    return text[:cut].rstrip() + "..."


def _user_turn_text(record: dict[str, Any]) -> str:
    """Extract plain text from a user record (string or text-block list)."""
    msg = record.get("message", {})
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                return block.get("text") or ""
            if isinstance(block, str):
                return block
    return ""


def preserve_prompt_newlines(text: str) -> str:
    """Preserve jsonl line breaks as markdown hard breaks inside paragraphs.

    Single ``\\n`` → trailing two spaces + newline (hard ``<br>`` after MD→HTML).
    Blank-line paragraph breaks (``\\n\\n``) stay paragraph breaks.
    """
    if not text or "\n" not in text:
        return text
    paragraphs = re.split(r"\n\n+", text)
    rebuilt: list[str] = []
    for para in paragraphs:
        lines = para.split("\n")
        rebuilt.append("  \n".join(lines))
    return "\n\n".join(rebuilt)


def normalize_claude_control_content(text: str) -> str:
    """Collapse Claude Code control envelopes to clean convert output (#229).

    - Caveat / stdout / args-only / system-notification content → ``""`` (omit the turn).
    - Slash-command envelopes → ``/name``; with non-empty ``<command-args>``,
      ``/name <args>`` (e.g. ``/implement-feature https://…``). Empty args stay bare ``/clear``.
    - ``<task-notification>`` envelopes stripped; leftover real prose kept.
    - Real user prose mixed with tags → tags stripped, prose kept.
    """
    if not text or not text.strip():
        return ""

    working = text
    if _SYSTEM_NOTIFICATION_HEADER_RE.search(working):
        working = _SYSTEM_NOTIFICATION_HEADER_RE.sub("", working)
        working = _SYSTEM_NOTIFICATION_BOILERPLATE_RE.sub("", working)

    if "<" not in working:
        return working.strip()

    command_label = ""
    command_args = ""
    for match in _CLAUDE_CONTROL_BLOCK_RE.finditer(working):
        tag = match.group(1).lower()
        inner = (match.group(2) or "").strip()
        if tag == "command-name" and inner:
            command_label = inner if inner.startswith("/") else f"/{inner.lstrip('/')}"
        elif tag == "command-args" and inner:
            command_args = inner

    stripped = _CLAUDE_CONTROL_BLOCK_RE.sub("", working)
    stripped = _CLAUDE_CONTROL_ORPHAN_RE.sub("", stripped)
    prose = stripped.strip()
    if prose:
        return prose
    if command_label and command_args:
        return f"{command_label} {command_args}"
    return command_label


def render_user_prompt(record: dict[str, Any], redact: Redactor, max_chars: int) -> str:
    content = record.get("message", {}).get("content", "")
    if not isinstance(content, str):
        return ""
    cleaned = normalize_claude_control_content(content)
    if not cleaned:
        return ""
    cleaned = preserve_prompt_newlines(cleaned)
    return truncate_chars(redact(cleaned), max_chars)


# ─── full markdown renderer ────────────────────────────────────────────────

_UUID_LIKE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)

# A UUID anchored at the *end* of a stem. Codex CLI names every
# transcript ``rollout-<ISO-timestamp>-<uuid>.jsonl``, so the stem
# starts with ``rollout-2026`` for every session and ``stem[:12]``
# collapses an entire project/day of Codex sessions onto one slug.
# Detecting the trailing UUID lets those stems take the same stable
# source-hash fallback that bare-UUID stems already use (#424).
_UUID_TRAILING = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


#: Characters that would let a store's own id leave its place in a filename.
_FILENAME_BREAKER = re.compile(r"[/\\\x00-\x1f]")


def _filename_id(value: str, source_path: Path) -> str:
    """Return ``value``, or a hash of the source when it is unsafe in a filename."""
    return _source_hash8(source_path) if _FILENAME_BREAKER.search(value) else value


def subagent_short_id(jsonl_path: Path, records: list[dict[str, Any]]) -> str:
    """Agent id that ends a subagent page's slug (``<slug>-subagent-<id>``).

    Stores that give every transcript the same filename name the agent in a
    ``subagentId`` record field.
    """
    recorded = first_field(records, "subagentId")
    if recorded:
        return _filename_id(recorded, jsonl_path)
    return jsonl_path.stem.replace("agent-", "")[:8]


def derive_session_slug(records: list[dict[str, Any]], jsonl_path: Path) -> str:
    """Derive a slug from session records or fall back to the filename.

    #424: when no ``slug`` field is in any record, the old fallback was
    ``jsonl_path.stem[:12]``. UUID-named transcripts (Claude Code emits
    these — ``b7f0e3c4-2189-4f8e-9e4f-...jsonl``) all collapsed onto
    the *same* 12-char prefix per project (``b7f0e3c4-21``), so two
    sessions in the same minute with that prefix produced the same
    canonical filename. Correctness was coupled to the disambig pass
    (#339); if the renderer ever moved first, this regressed silently.

    Fix: detect UUID-shaped stems and fall back to the same stable
    8-char source hash the disambig pass uses (``_source_hash8``).
    Two distinct UUIDs always produce distinct hashes, so the canonical
    slug is unique without leaning on disambig. Non-UUID stems keep
    the historical 12-char prefix to preserve human-readable slugs
    for projects that name their JSONLs deliberately.
    """
    for r in records:
        slug = r.get("slug")
        if slug:
            return _filename_id(str(slug), jsonl_path)
    stem = jsonl_path.stem
    # #arch-l3 (#625): the 8-char vs 12-char split is intentional, not
    # a drift. UUID stems get the stable hash because every UUID shares
    # the same 12-char prefix per project; deliberate human-named stems
    # get the 12-char prefix because it preserves readability. Don't
    # collapse them — a single rule loses one of the two properties.
    if _UUID_LIKE.match(stem):
        return _source_hash8(jsonl_path)
    if not stem:
        # Empty stem (rare — would require a literal ``.jsonl`` filename).
        return _source_hash8(jsonl_path)
    # Codex CLI stems carry a UUID at the *end* (``rollout-<ts>-<uuid>``)
    # but a fixed ``rollout-2026`` prefix; the 12-char prefix would
    # collapse every Codex session per project/day onto one slug. Treat
    # a trailing UUID like a bare UUID — stable source hash, unique per
    # source file — instead of leaning on the disambig pass.
    if _UUID_TRAILING.search(stem):
        return _source_hash8(jsonl_path)
    return stem[:12]


#: Session header text for a field the agent's store does not hold.
NOT_RECORDED = "not recorded"


def session_title(slug: str, date_str: str) -> str:
    """Frontmatter ``title`` the converter gives a session transcript."""
    return f"Session: {slug} — {date_str}"


def flat_output_name(
    started: datetime,
    project_slug: str,
    slug: str,
    *,
    disambiguator: str = "",
) -> str:
    """Build a flat filename: ``YYYY-MM-DDTHH-MM-project-slug.md``.

    The date+time+project+slug format ensures chronological sort,
    project traceability, and uniqueness without nested directories.

    Note (#arch-l2 / #624): the ``slug`` argument may already carry a
    ``-subagent-<agent_id>`` suffix when the caller is rendering a
    sub-agent transcript. ``flat_output_name`` does NOT add that
    suffix itself — it's mixed in upstream (see ``render_session_*``
    sites in this file) so this helper stays single-purpose.

    ``disambiguator`` (#339): when two distinct source jsonls would
    produce the same filename (subagents that inherit the parent's
    start-time + slug, or top-level sessions that happen to start in
    the same minute), the caller passes a short stable hash of the
    source path here and we append ``--<hash>`` before ``.md``.
    """
    return session_output_name(started.strftime("%Y-%m-%dT%H-%M"), project_slug, slug, disambiguator)


def session_output_name(stamp: str, project_slug: str, slug: str, disambiguator: str = "") -> str:
    suffix = f"--{disambiguator}.md" if disambiguator else ".md"
    # The build uses this same stem for a session's .html page.
    return bounded_filename(f"{stamp}-{project_slug}-", slug, suffix, reserve=len(".html") - len(".md"))


def _source_hash8(source_path: Path) -> str:
    """Stable 8-char SHA-256 of a source path — used as a filename
    disambiguator when two jsonls would otherwise collide (#339)."""
    return hashlib.sha256(str(source_path).encode("utf-8")).hexdigest()[:8]


_SESSION_ID_LINE = re.compile(r"^sessionId:\s*(\S+)\s*$", re.MULTILINE)


def _frontmatter_session_id(text: str) -> str:
    """Extract the ``sessionId:`` frontmatter value from rendered markdown.

    Only the head of the document is inspected so a transcript body that
    happens to contain the literal string can't spoof the check.
    """
    match = _SESSION_ID_LINE.search(text[:4096])
    return match.group(1) if match else ""


def _same_session_output(out_path: Path, own_session_id: str) -> bool:
    """True when the existing raw file was rendered from the same session.

    Ownership is decided by comparing frontmatter ``sessionId`` values —
    a stable per-source identifier every adapter-rendered page carries.
    Any doubt (missing id, unreadable file) returns False so the caller
    falls back to the conservative collision path.
    """
    if not own_session_id:
        return False
    try:
        with open(out_path, encoding="utf-8", errors="replace") as fh:
            head = fh.read(4096)
    except OSError:
        return False
    existing_id = _frontmatter_session_id(head)
    return bool(existing_id) and existing_id == own_session_id


def _existing_claude_output(
    out_dir: Path, started: datetime, slug: str, source: Path,
    project: str, encoded_project: str, session_id: str,
) -> tuple[str, str] | None:
    """Keep resumed sessions at their existing filename until migration."""
    suffix = _source_hash8(source)
    for candidate in (project, encoded_project):
        for disambiguator in ("", suffix):
            name = flat_output_name(started, candidate, slug, disambiguator=disambiguator)
            if _same_session_output(out_dir / name, session_id):
                return name, candidate
    return None


def _md_output_owned(out_path: Path, new_text: str) -> bool:
    """True when the existing ``.md`` raw file is this source's prior copy.

    Notes-intake adapters (Obsidian, …) copy redacted source text and
    typically have no ``sessionId``. A dest without a sessionId is treated
    as our prior write so lookback GC cannot permanently quarantine notes.
    A dest that *does* carry a sessionId is some other session's page —
    leave the immutability guard in place.
    """
    if not out_path.is_file():
        return False
    try:
        existing = out_path.read_text(encoding="utf-8")
    except OSError:
        return False
    if existing == new_text:
        return True
    return not _frontmatter_session_id(existing)


def _adapter_tag(adapter_name: str) -> str:
    """Normalise an adapter registry name for the frontmatter ``tags``
    field.  Matches the convention used across the codebase:

    * ``claude_code`` → ``claude-code``
    * ``codex_cli``   → ``codex-cli``
    * ``copilot-chat`` → ``copilot-chat`` (already hyphenated)
    * unknown / empty → ``claude-code`` (back-compat default so the
      auto-tagger never emits an empty tag)
    """
    if not adapter_name:
        return "claude-code"
    normalised = adapter_name.strip().replace("_", "-")
    # Whitespace-only input strips to empty — fall back to the default.
    if not normalised:
        return "claude-code"
    return normalised


def _description_band_label(line: str) -> str:
    """Human label for eval tables (#249)."""
    base = _classify_description_candidate(line)
    if base == TYPE_BASE_BARE:
        return "bare_slash"
    if base == TYPE_BASE_SHORT_ARGS:
        return "slash_short_args"
    m = _SLASH_CMD_RE.match(line.strip())
    if m:
        return "slash_long_args"
    return "prose"


def rank_description_candidates(
    records: list[dict[str, Any]],
    *,
    normalize_user_prompt: Callable[[str], str] | None = None,
) -> list[dict[str, Any]]:
    """Return scored user-prompt candidates (best first) for eval / debugging.

    Each item: ``index``, ``text``, ``score``, ``band``.
    """
    normalize = normalize_user_prompt or (lambda t: (t or "").strip())
    ranked: list[dict[str, Any]] = []
    user_index = 0
    for r in records:
        if not isinstance(r, dict) or r.get("type") != "user":
            continue
        raw = _user_turn_text(r)
        cleaned = normalize(raw) if raw else ""
        if not cleaned:
            continue
        candidate = ""
        for raw_line in cleaned.splitlines():
            line = raw_line.strip()
            if line and _description_candidate_has_alnum(line):
                candidate = line
                break
        if not candidate:
            continue
        score = _score_description_candidate(candidate, user_index)
        ranked.append(
            {
                "index": user_index,
                "text": candidate,
                "score": score,
                "band": _description_band_label(candidate),
            }
        )
        user_index += 1
    ranked.sort(key=lambda row: (-row["score"], row["index"]))
    return ranked


def derive_description(
    records: list[dict[str, Any]],
    redact: Redactor,
    *,
    normalize_user_prompt: Callable[[str], str] | None = None,
) -> str:
    """#249: score every user prompt; pick the highest for ``description:``.

    Per user turn: extract text → ``normalize_user_prompt`` (default: strip) →
    first non-empty line → candidate. Candidates with no Unicode alphanumeric
    character are skipped. Score =
    ``type_base + position_bonus + length_bonus(min(len, 120))``.
    Max score wins; ties keep the earlier index. Winner is redacted and
    truncated to ``DESC_MAX_CHARS`` on a word boundary. If every candidate is
    rejected, returns ``""``.

    Old English soft-ack / continuation / chrome-skip / dump-skip filters are
    intentionally gone — type bands + position cover maintenance vs task.
    """
    ranked = rank_description_candidates(
        records, normalize_user_prompt=normalize_user_prompt
    )
    if not ranked:
        return ""
    return redact(_truncate_description(str(ranked[0]["text"])))


def render_session_markdown(
    records: list[dict[str, Any]],
    jsonl_path: Path,
    project_slug: str,
    redact: Redactor,
    config: dict[str, Any],
    is_subagent_file: bool,
    adapter_name: str = "claude_code",
    is_headless: bool | None = None,
    adapter: Any | None = None,
) -> tuple[str, str, datetime]:
    started = first_record_time(records) or datetime.now(UTC)
    ended = latest_record_time(records) or started
    date_str = started.strftime("%Y-%m-%d")

    session_id = first_field(records, "sessionId") or jsonl_path.stem
    slug = derive_session_slug(records, jsonl_path)
    if is_subagent_file:
        slug = f"{slug}-subagent-{subagent_short_id(jsonl_path, records)}"

    cwd = first_field(records, "cwd")
    git_branch = first_field(records, "gitBranch")
    permission_mode = first_field(records, "permissionMode")
    # #8 follow-up: persist the headless discriminators. `exclude_headless`
    # filters at ingest, but a session already in raw/ carried no record of
    # how it was launched, so nothing downstream could tell an automated
    # `claude -p` run from a real one. Synthesis needs that (a headless run
    # is the wiki's own output, not material worth a page), and without it
    # the only recourse is guessing from message counts.
    # #180: prefer the adapter-computed flag from ``convert_all``; fall back
    # to the Claude module helper for direct test / legacy call sites.
    entrypoint = first_field(records, "entrypoint")
    prompt_source = first_field(records, "promptSource")
    # #180 Cursor Agent CLI audit fields (absent on Claude / other adapters).
    approval_mode = first_field(records, "approvalMode")
    subagent_type_name = first_field(records, "subagentTypeName")
    headless = (
        bool(is_headless)
        if is_headless is not None
        else is_headless_session(records)
    )
    model = most_common_model(records)
    tools_used = extract_tools_used(records)
    u_count = count_user_messages(records)
    t_count = count_tool_calls(records)

    # v0.8 (#63) structured metrics — JSON inline in frontmatter
    tool_counts = compute_tool_counts(records)
    token_totals = compute_token_totals(records)
    turn_count = compute_turn_count(records)
    hour_buckets = compute_hour_buckets(records)
    duration_seconds = compute_duration_seconds(records)

    title = session_title(slug, date_str)
    # #346: emit the actual adapter name instead of hardcoding
    # ``claude-code`` — codex_cli / cursor / copilot-chat / gemini_cli
    # sessions were mis-tagged and grouped under the wrong chip on
    # the compiled site.
    tag_adapter = _adapter_tag(adapter_name)
    # #249: assigned session name wins; else scored user-prompt fallback.
    active = adapter
    if active is None and adapter_name:
        cls = REGISTRY.get(adapter_name)
        if cls is not None:
            try:
                active = cls()
            except Exception:
                active = None
    assigned = ""
    if active is not None:
        try:
            getter = getattr(active, "assigned_session_name", None)
            raw_name = getter(jsonl_path, records) if callable(getter) else None
        except Exception:
            raw_name = None
        if isinstance(raw_name, str) and raw_name.strip():
            # Single frontmatter-safe line (scored path already uses first line).
            assigned = ""
            for raw_line in raw_name.splitlines():
                line = raw_line.strip()
                if line:
                    assigned = line
                    break
            # Punctuation-only assigned titles are not usable subtitles (#249).
            if assigned and not _description_candidate_has_alnum(assigned):
                assigned = ""
    if assigned:
        description = redact(_truncate_description(assigned))
    else:
        # Duck-typed test adapters may omit BaseAdapter hooks (#249).
        normalize = getattr(active, "normalize_user_prompt", None) if active else None
        if not callable(normalize):
            normalize = None
        description = derive_description(
            records, redact, normalize_user_prompt=normalize
        )
    # YAML-escape inner double quotes so the frontmatter parser doesn't
    # truncate at the first internal `"`.
    description_safe = description.replace("\\", "\\\\").replace('"', '\\"')
    front = [
        "---",
        f'title: "{title}"',
        "type: source",
        f'description: "{description_safe}"',
        f"tags: [{tag_adapter}, session-transcript]",
        f"date: {date_str}",
        f"source_file: raw/sessions/{flat_output_name(started, project_slug, slug)}",
        f"sessionId: {session_id}",
        f"slug: {slug}",
        f"project: {project_slug}",
        f"started: {started.isoformat()}",
        f"ended: {ended.isoformat()}",
        f"cwd: {redact(cwd)}",
        f"gitBranch: {git_branch}",
        f"permissionMode: {permission_mode}",
        f"model: {model}",
        f"user_messages: {u_count}",
        f"tool_calls: {t_count}",
        f"tools_used: [{', '.join(tools_used)}]",
        # v0.8 — structured metrics (JSON inline so the simple frontmatter
        # parser stores them as strings; consumers json.loads() on demand).
        f"tool_counts: {json.dumps(tool_counts, sort_keys=False)}",
    ]
    # Omit empty token_totals — sessions without LLM usage must not look
    # "known" to Analytics Tokens (#323 / local review B1 origin).
    if _token_totals_nonempty(token_totals):
        front.append(f"token_totals: {json.dumps(token_totals, sort_keys=False)}")
    front.extend([
        f"turn_count: {turn_count}",
        f"hour_buckets: {json.dumps(hour_buckets, sort_keys=False)}",
        f"duration_seconds: {duration_seconds}",
        f"is_subagent: {str(is_subagent_file).lower()}",
        f"entrypoint: {entrypoint}",
        f"promptSource: {prompt_source}",
        f"is_headless: {str(headless).lower()}",
    ])
    # Optional Cursor Agent CLI launch audit (#180) — only when present so
    # Claude / other adapters keep the same frontmatter shape.
    if approval_mode:
        front.append(f"approvalMode: {approval_mode}")
    if subagent_type_name:
        front.append(f"subagentTypeName: {subagent_type_name}")
    front.extend([
        "---",
        "",
    ])

    body: list[str] = [
        f"# {title}",
        "",
        " · ".join(
            f"**{label}:** " + (f"`{value}`" if value else NOT_RECORDED)
            for label, value in (
                ("Project", project_slug),
                ("Branch", git_branch),
                ("Mode", permission_mode),
                ("Model", model),
            )
        ),
        "",
        f"**Stats:** {u_count} user messages, {t_count} tool calls, tools used: {', '.join(tools_used) if tools_used else 'none'}.",
        "",
        "## Conversation",
        "",
    ]

    max_user_chars = config.get("truncation", {}).get("user_prompt_chars", 4000)
    turn_idx = 0
    assistant_open = False
    for r in records:
        if is_real_user_prompt(r):
            prompt = render_user_prompt(r, redact, max_user_chars)
            if not prompt:
                # #229: omit caveat-/command-envelope-only turns.
                continue
            turn_idx += 1
            assistant_open = False
            body.append(f"### Turn {turn_idx} — User")
            body.append("")
            body.append(prompt)
            body.append("")
        elif r.get("type") == "assistant":
            text, tools = render_assistant_message(r, redact, config)
            if not text and not tools:
                continue
            if not assistant_open:
                body.append(f"### Turn {turn_idx} — Assistant")
                body.append("")
                assistant_open = True
            if text:
                body.append(text)
                body.append("")
            if tools:
                body.append("**Tools used:**")
                body.append("")
                for t in tools:
                    body.append(f"- {t}")
                body.append("")
        elif is_tool_result_delivery(r):
            results = render_tool_results(r, redact, config)
            if not results:
                continue
            if not assistant_open:
                body.append(f"### Turn {turn_idx} — Assistant")
                body.append("")
                assistant_open = True
            body.append("**Tool results:**")
            body.append("")
            body.extend(results)
            body.append("")

    md = "\n".join(front + body).rstrip() + "\n"
    return md, slug, started


# ─── orchestration ─────────────────────────────────────────────────────────

def discover_lookback_refs(adapter: Any, since_dt: datetime | None) -> list[Any]:
    """Discover an adapter's session refs inside the effective lookback.

    Passes ``since_dt`` to ``discover_session_refs`` only when its signature
    accepts it (#192: older overrides take no arguments), then drops refs whose
    mtime is before the lookback. Shared by ``convert_all`` and the
    ``sync --status`` pending count so both see the same candidates.
    """
    discover = adapter.discover_session_refs
    try:
        params = inspect.signature(discover).parameters
    except (TypeError, ValueError):
        params = {}
    if "since_dt" in params or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    ):
        refs = discover(since_dt=since_dt)
    else:
        refs = discover()
    # Early mtime prune before any load (#192 hybrid). Cursor (and similar)
    # may already have filtered in discover; this is the shared safety net.
    if since_dt is not None:
        since_ts = since_dt.timestamp()
        refs = [ref for ref in refs if ref.mtime >= since_ts]
    return refs


def convert_all(
    adapters: list[str] | None = None,
    out_dir: Path | None = None,
    state_file: Path | None = None,
    config_file: Path | None = None,
    ignore_file: Path = DEFAULT_IGNORE_FILE,
    since: str | None = None,
    project: str | None = None,
    include_current: bool = False,
    force: bool = False,
    dry_run: bool = False,
    fail_on_errors: bool = False,
    no_adapters_ok: bool = False,
) -> int:
    """Main entry: convert new sessions across all enabled adapters.

    Returns 0 when the run completes, 1 when no adapters are available,
    2 on bad arguments.

    ``no_adapters_ok`` makes a machine with no session-store adapter a
    no-op returning 0 instead of a failure. Callers that run this as one
    stage of a larger pipeline pass it: a vault fed only by ``llmwiki
    add`` has no agent installed to sync from, and that is a description
    of the machine rather than a fault in the run. A bare ``llmwiki
    sync`` leaves it off, because there the user asked for exactly this
    and an empty result is worth an exit code.
    Per-file conversion errors do NOT fail the run by default — each one
    is counted in the summary, recorded in the quarantine, and visible
    via ``sync --status``, and the rest of the corpus still converts.
    Pass ``fail_on_errors=True`` (CLI: ``--fail-on-errors``) to exit 1
    when any file errored — for CI-style callers that want a hard gate.
    """
    out_dir = resolve_vault_dir(out_dir, DEFAULT_OUT_DIR, "raw", "sessions")
    state_file = _resolve_state_file(state_file)
    config = _resolve_convert_config(config_file)
    state = load_state(state_file, adapter_names=list(REGISTRY.keys()), persist=not dry_run)
    redact = Redactor(config)
    ignore = IgnoreMatcher.from_file(ignore_file)
    if ignore:
        print(f"==> loaded {len(ignore)} pattern(s) from {ignore_file.name}")

    drop_types = config.get("filters", {}).get("drop_record_types", [])
    live_minutes = config.get("filters", {}).get("live_session_minutes", 60)
    live_cutoff = datetime.now(UTC) - timedelta(minutes=live_minutes)
    exclude_headless = config.get("filters", {}).get("exclude_headless", True)
    exclude_empty = config.get("filters", {}).get("exclude_empty", True)
    exclude_temp_cwd = config.get("filters", {}).get("exclude_temp_cwd", False)
    # #30: "off" drops subagent transcripts before they ever hit raw/. The
    # "only-raw"/"all" modes both convert them here (they diverge only in
    # synthesis), so sync only cares about the "off" case.
    include_subagents = resolve_include_subagents(config)

    try:
        selected = select_sync_adapters(config, adapters or None)
    except ValueError as e:
        print(f"error: {e}. Try: {', '.join(REGISTRY)}", file=sys.stderr)
        return 2

    if not selected:
        if no_adapters_ok:
            print("  no session-store adapter installed — nothing to convert")
            return 0
        print(
            "No session stores available for sync. "
            "Run `llmwiki adapters` or `llmwiki configure-sources`.",
            file=sys.stderr,
        )
        return 1

    _drop_outdated_stamps(state, selected, _read_unified_state(state_file)["sync"]["adapters"])

    converted = unchanged = live = filtered = ignored_count = errors = 0
    # #8: track the two default-on content filters separately from the
    # generic `filtered` bucket. Excluding headless/temp sessions can drop
    # the large majority of a corpus (a synth-heavy corpus is ~94% headless
    # `claude -p` runs), so surface the count instead of silently folding
    # it into `filtered` — otherwise the user has no idea why their session
    # history didn't land in the wiki, nor which toggle to flip to get it.
    excluded_headless = excluded_empty = excluded_temp = excluded_subagents = 0

    # G-03 (#289): per-adapter counters so `llmwiki sync --status` can
    # report which adapter saw what. Written under ``_counters`` in the
    # state file so there's no separate persistence surface to maintain.
    counters: dict[str, dict[str, int]] = {}
    # #422: per-adapter import-freshness records, merged into sync.adapters.
    freshness: dict[str, dict[str, Any]] = {}

    def _bump(adapter_name: str, field: str) -> None:
        c = counters.setdefault(adapter_name, {
            "discovered": 0, "converted": 0, "unchanged": 0, "live": 0,
            "filtered": 0, "ignored": 0, "errored": 0,
        })
        c[field] = c.get(field, 0) + 1

    # Names claimed by this sync run. Independent of --force and of the
    # state file — its sole purpose is to stop two source jsonls in this
    # single run from writing to the same canonical filename. Without this
    # set, `sync --force` silently overwrote colliding outputs because the
    # disambiguator on disk was gated on ``not force`` (bug #339).
    names_written_this_run: set[str] = set()
    # #192: durable (config) lookbacks for post-run sync.files GC.
    # CLI ``--since`` must not drive persistent GC; notes intake is not GC'd.
    durable_lookbacks: dict[str, datetime] = {}
    vault_root = _vault_root_from_sessions_out(out_dir)
    site_dir = vault_root / "site" if (vault_root / "site").is_dir() else None
    if vault_root is not None:
        set_active_vault(vault_root)
        for line in sync_cursor_usage_ledger(vault_root, config, dry_run=dry_run):
            print(f"  {line}")
        if not dry_run:
            apply_ledger_totals_to_raw_sessions(vault_root, config, dry_run=False)
        for line in sync_cursor_usage_api(vault_root, config, dry_run=dry_run):
            print(f"  {line}")

    for cls in selected:
        try:
            # #192: per-adapter lookback (CLI --since still overrides every source).
            since_dt = resolve_effective_since(since, config, cls.name)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        try:
            durable_dt = resolve_effective_since(None, config, cls.name)
        except ValueError:
            durable_dt = None
        if durable_dt is not None and getattr(cls, "is_ai_session", True):
            durable_lookbacks[cls.name] = durable_dt
        reader_version = getattr(cls, "reader_version", 1)
        print(f"==> adapter: {cls.name}")
        try:
            adapter = cls(config)
            sessions = discover_lookback_refs(adapter, since_dt)
        except Exception as e:  # noqa: BLE001 — one store must not stop the others
            # #422: an unreadable store is an error the Home banner shows,
            # not a crash that kills every later adapter.
            store_error = f"{type(e).__name__}: {e}"[:STORE_ERROR_MAX]
            print(f"error: {cls.name}: could not list sessions: {store_error}", file=sys.stderr)
            errors += 1
            _bump(cls.name, "errored")
            freshness[cls.name] = _freshness_record(
                cls.name, converted=0, failed=1, refs=[], error=store_error,
                history_import=_newest_stamp(state, cls.name),
                reader_version=reader_version,
            )
            continue
        # R5: primary count is after early filter ("what we have"), not the
        # full-store discovered total.
        print(f"  candidates: {len(sessions)} (after lookback filter)")
        counters.setdefault(cls.name, {
            "discovered": 0, "converted": 0, "unchanged": 0, "live": 0,
            "filtered": 0, "ignored": 0, "errored": 0,
        })
        counters[cls.name]["discovered"] = len(sessions)
        empty_after_parse = 0
        saw_nonempty_records = False
        adapter_synced = 0
        for ref in sessions:
            # #2 SessionRef: mtime + portable key come from the ref so
            # DB-row / non-file adapters need not create stub files.
            # File adapters get the same keys as before via the default
            # discover_session_refs wrap (#arch-h9 mtime-first still holds).
            mtime = ref.mtime
            path = Path(ref.locator)
            key = f"{cls.name}::{ref.key}"
            stored_mtime = None if force else mtime_from_state(state.get(key))
            if stored_mtime is not None and abs(stored_mtime - mtime) <= 1e-6:
                unchanged += 1
                _bump(cls.name, "unchanged")
                continue

            # Now we know we have to look at the file content — derive
            # slug + run filters. Anything that bails after this point
            # has had to pay the slug cost, but that's true for every
            # session that actually gets converted.
            encoded_project = project_slug = adapter.derive_project_slug(path)
            # Claude Code's directory encoding loses native-script letters.
            # Its filters need the final slug from the transcript's cwd.
            use_native_cwd = cls.name == "claude_code" and path.suffix == ".jsonl"
            if not use_native_cwd and project and project not in project_slug:
                filtered += 1
                _bump(cls.name, "filtered")
                continue
            if ignore and ignore.is_ignored(project=encoded_project, filename=path.name):
                ignored_count += 1
                _bump(cls.name, "ignored")
                continue

            # A forced run drops the stamp of each session it attempts, so one
            # that does not finish is retried by the next sync. Sessions that
            # --project, the ignore file or the lookback leaves out keep theirs.
            # A Claude Code session that cannot be read is retried even under
            # another --project: its project is known only once it loads.
            forced_stamp = state.pop(key, None) if force else None

            # Markdown-source adapters (e.g. Obsidian) route through a simple
            # copy-with-redaction path rather than parse_jsonl.
            if path.suffix == ".md":
                try:
                    text = path.read_text(encoding="utf-8")
                except OSError as e:
                    errors += 1
                    _bump(cls.name, "errored")
                    _quarantine_add(cls.name, str(path), f"read failed: {e}")
                    continue
                if len(text) < 50:
                    filtered += 1
                    _bump(cls.name, "filtered")
                    continue
                out_name = f"{project_slug}-{path.stem}.md"
                out_path = out_dir / out_name
                if dry_run:
                    print(f"  [dry-run] {out_path.relative_to(REPO_ROOT) if out_path.is_relative_to(REPO_ROOT) else out_path} ({len(text)} bytes)")
                else:
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        redacted = redact(text)
                        _raw_write_guard(
                            out_path,
                            force=force,
                            source=str(path),
                            adapter_name=cls.name,
                            owned=_md_output_owned(out_path, redacted),
                        )
                    except FileExistsError as e:
                        errors += 1
                        _bump(cls.name, "errored")
                        _quarantine_add(cls.name, str(path), str(e))
                        continue
                    out_path.write_text(redacted, encoding="utf-8")
                    state[key] = mtime_to_iso(mtime)
                converted += 1
                adapter_synced += 1
                _bump(cls.name, "converted")
                continue

            # #493: PDF dispatch removed. There was never a concrete PDF
            # adapter — `adapter.convert_pdf` raised AttributeError on
            # every adapter, the exception got swallowed into
            # `_quarantine_add`, and the user saw a confusing
            # "'XAdapter' object has no attribute 'convert_pdf'" entry.
            # README also lied about a "PDF Production v0.5" adapter
            # that never existed. If a real PDF adapter ships later it
            # can re-add this branch and declare `convert_pdf` on
            # `BaseAdapter` properly.

            # #487: parse_jsonl now re-raises OSError so we can route I/O
            # failures through the quarantine + 'errored' bucket the same
            # way write failures do. Previously the helper swallowed them
            # and the file silently became 'filtered' (zero records).
            # #adapter-load-records: adapters whose store is not line-delimited
            # JSON (e.g. Cursor CLI's SQLite store.db) override load_records();
            # the default delegates to parse_jsonl, so JSONL adapters are
            # unchanged. Keeps non-JSONL session stores out of the main loop.
            try:
                records = adapter.load_records(path)
            except OSError as e:
                print(f"  error: {path.name}: {e}", file=sys.stderr)
                errors += 1
                _bump(cls.name, "errored")
                _quarantine_add(cls.name, str(path), f"load_records I/O failed: {e}")
                continue
            # v0.5 (#109): normalize agent-specific records into the shared
            # Claude-style format before filtering/rendering. This lets each
            # adapter translate its native schema without touching the shared
            # renderer. The default implementation is a no-op for Claude Code.
            loaded_any = bool(records)
            loaded = records
            try:
                records = adapter.normalize_records(records)
                abandoned = not records and loaded_any and adapter.holds_no_conversation(loaded)
            except Exception as e:
                # Stores change without notice; one odd file must not end the run.
                reason = f"{UNREADABLE_REASON}: {type(e).__name__}: {e}"
                print(f"  error: {cls.name}: {path.name}: {reason}", file=sys.stderr)
                errors += 1
                _bump(cls.name, "errored")
                _quarantine_add(cls.name, str(path), reason)
                continue
            if abandoned:
                # A recognised session with nothing in it yet: a quiet skip.
                filtered += 1
                _bump(cls.name, "filtered")
                continue
            if not records and mtime > live_cutoff.timestamp() and not include_current:
                # Still being written (e.g. a half-flushed first line): live,
                # not unreadable. Unstamped, so the next sync looks again.
                live += 1
                _bump(cls.name, "live")
                continue
            if not records and (loaded_any or _is_nonempty_file(path)):
                # #422: the store had content but the importer read no
                # conversation out of it — most often a store-format change.
                # Count it as an error (Home Sync problem) instead of a quiet
                # skip, and leave sync.files unstamped so the next sync retries.
                print(f"  error: {cls.name}: {path.name}: {UNREADABLE_REASON}", file=sys.stderr)
                errors += 1
                _bump(cls.name, "errored")
                _quarantine_add(cls.name, str(path), UNREADABLE_REASON)
                continue
            records = filter_records(records, drop_types)
            if use_native_cwd:
                project_slug = project_slug_from_native_cwd(redact(first_field(records, "cwd"))) or project_slug
                if project and project not in project_slug:
                    _restore_stamp(state, key, forced_stamp)
                    filtered += 1
                    _bump(cls.name, "filtered")
                    continue
                if project_slug != encoded_project and ignore and ignore.is_ignored(project=project_slug, filename=path.name):
                    _restore_stamp(state, key, forced_stamp)
                    ignored_count += 1
                    _bump(cls.name, "ignored")
                    continue
            if not records:
                filtered += 1
                empty_after_parse += 1
                _bump(cls.name, "filtered")
                continue
            saw_nonempty_records = True
            # #8 / #180: drop headless automated launches and throwaway
            # temp-cwd sessions before they ever become a wiki page. The
            # headless filter is what breaks the synthesis feedback loop
            # (each synth `claude -p` is itself logged as a new session).
            # Detection is per-adapter via ``is_headless_session``; the
            # aggregate ``excluded_headless`` summary stays one count (no
            # per-adapter breakdown). Persist the mtime on exclusion so a
            # no-op re-sync short-circuits at the mtime check instead of
            # re-opening + re-parsing every filtered file. On a synth-heavy
            # corpus that's ~94% of sessions, so without this each sync
            # re-reads hundreds of files only to drop them again. Trade-off:
            # re-enabling a filter later requires `sync --force` to
            # reconsider files already recorded here (they otherwise
            # register as "unchanged").
            headless = adapter.is_headless_session(records)
            if exclude_headless and headless:
                filtered += 1
                excluded_headless += 1
                _bump(cls.name, "filtered")
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=False,
                    metrics_only=True,
                    dry_run=dry_run,
                )
                if not dry_run:
                    state[key] = mtime_to_iso(mtime)
                continue
            if exclude_empty and is_empty_session(records):
                filtered += 1
                excluded_empty += 1
                _bump(cls.name, "filtered")
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=False,
                    metrics_only=True,
                    dry_run=dry_run,
                )
                if not dry_run:
                    state[key] = mtime_to_iso(mtime)
                continue
            if exclude_temp_cwd and is_temp_cwd_session(records):
                filtered += 1
                excluded_temp += 1
                _bump(cls.name, "filtered")
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=False,
                    metrics_only=True,
                    dry_run=dry_run,
                )
                if not dry_run:
                    state[key] = mtime_to_iso(mtime)
                continue
            # #30: compute once here so the "off" filter and the render call
            # below share a single is_subagent classification.
            is_subagent_file = adapter.is_subagent(path)
            if include_subagents == "off" and is_subagent_file:
                filtered += 1
                excluded_subagents += 1
                _bump(cls.name, "filtered")
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=False,
                    metrics_only=True,
                    dry_run=dry_run,
                )
                if not dry_run:
                    state[key] = mtime_to_iso(mtime)
                continue
            last_t = latest_record_time(records)
            if last_t and last_t > live_cutoff and not include_current:
                live += 1
                _bump(cls.name, "live")
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=False,
                    metrics_only=True,
                    dry_run=dry_run,
                )
                continue
            if since_dt and last_t and last_t < since_dt:
                # Lookback-only skip: do NOT stamp sync.files — widening
                # lookback later must still reconsider these on a normal sync.
                _restore_stamp(state, key, forced_stamp)
                filtered += 1
                _bump(cls.name, "filtered")
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=False,
                    metrics_only=True,
                    dry_run=dry_run,
                )
                continue
            try:
                md, slug, started = render_session_markdown(
                    records, path, project_slug, redact, config,
                    is_subagent_file,
                    adapter_name=cls.name,
                    is_headless=headless,
                    adapter=adapter,
                )
            except Exception as e:
                print(f"  error: {path.name}: {e}", file=sys.stderr)
                errors += 1
                _bump(cls.name, "errored")
                _quarantine_add(cls.name, str(path), f"render failed: {e}")
                continue
            rendered_name = out_name = flat_output_name(started, project_slug, slug)
            own_session_id = _frontmatter_session_id(md)
            if use_native_cwd and project_slug != encoded_project:
                existing = _existing_claude_output(
                    out_dir, started, slug, path, project_slug, encoded_project, own_session_id,
                )
                if existing:
                    out_name, stored_project = existing
                    if stored_project != project_slug:
                        md = md.replace(f"\nproject: {project_slug}\n", f"\nproject: {stored_project}\n", 1)
                        project_slug = stored_project
            out_path = out_dir / out_name
            # #339: disambiguate when the canonical name would collide with
            # a DIFFERENT source. Two cases, both must trigger the retry:
            #   (a) Another source in THIS sync run already claimed the
            #       canonical name. Independent of --force — otherwise
            #       `sync --force` silently overwrites sibling sessions
            #       whose project+date+slug happen to collide (~200
            #       dropped sessions on a real claude-code corpus).
            #   (b) Canonical exists on disk and belongs to a different
            #       session (frontmatter ``sessionId`` mismatch). Only
            #       consulted when --force is off; under --force the user
            #       has explicitly asked to overwrite their own prior
            #       outputs.
            # Ownership matters: a mtime/state-based test for (b) is also
            # true for a file WE wrote whose source has since changed
            # (resumed session) — and for the whole corpus when the state
            # file is lost. Both misfire as "foreign collision" and
            # duplicate each affected session into a ``--<hash>``
            # (double-slug) sibling. A matching sessionId means the
            # existing file is this source's own prior output, so
            # re-converting updates it in place.
            overwrite_own = False
            needs_disambig = False
            if not dry_run:
                if out_name in names_written_this_run:
                    needs_disambig = True
                elif not force and out_path.exists():
                    if _same_session_output(out_path, own_session_id):
                        overwrite_own = True
                    else:
                        needs_disambig = True
            if needs_disambig:
                out_name = flat_output_name(
                    started, project_slug, slug,
                    disambiguator=_source_hash8(path),
                )
                out_path = out_dir / out_name
                # The disambiguated name is a stable hash of THIS source
                # path, so a file already sitting there can only be a
                # prior run's output for the same source (or an
                # astronomically unlikely hash collision — which the
                # sessionId comparison rules out). Overwriting it is the
                # same in-place update as the canonical case; without
                # this, a source that changes twice after a collision
                # errors on every sync forever.
                if (
                    not force
                    and out_path.exists()
                    and _same_session_output(out_path, own_session_id)
                ):
                    overwrite_own = True
            # Collision retry and legacy-name reuse can both change the final
            # filename. Keep provenance pointed at the file we actually wrote.
            if out_name != rendered_name:
                md = re.sub(
                    r"^source_file: raw/sessions/[^\n]+$",
                    f"source_file: raw/sessions/{out_name}",
                    md,
                    count=1,
                    flags=re.MULTILINE,
                )
            if not dry_run:
                names_written_this_run.add(out_name)
            if dry_run:
                # #426 sister fix: mirror the defensive `is_relative_to` check
                # the verbatim-text branch above already had so dry-run on
                # out_dir paths outside REPO_ROOT (e.g. test fixtures, vault
                # overlays) doesn't crash on `relative_to`.
                shown = (
                    out_path.relative_to(REPO_ROOT)
                    if out_path.is_relative_to(REPO_ROOT) else out_path
                )
                print(f"  [dry-run] {shown} ({len(md)} bytes)")
            else:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    _raw_write_guard(out_path, force=force, source=str(path),
                                     adapter_name=cls.name, owned=overwrite_own)
                except FileExistsError as e:
                    errors += 1
                    _bump(cls.name, "errored")
                    _quarantine_add(cls.name, str(path), str(e))
                    continue
                out_path.write_text(md, encoding="utf-8")
                state[key] = mtime_to_iso(mtime)
                ended_activity = latest_record_time(records) or started
                _upsert_session_tokens_from_convert(
                    vault_root,
                    site_dir,
                    records=records,
                    path=path,
                    agent=cls.name,
                    mtime=mtime,
                    in_raw=True,
                    metrics_only=False,
                    ended=ended_activity,
                    dry_run=False,
                )
                # Self-heal: a source that converts cleanly no longer
                # belongs in the quarantine, whatever it was stuck on
                # before. Without this, fixed sources linger in
                # `sync --status` until someone runs `quarantine clear`.
                _quarantine_clear(str(path), adapter=cls.name)
            converted += 1
            adapter_synced += 1
            _bump(cls.name, "converted")

        print(f"  synced: {adapter_synced}")
        freshness[cls.name] = _freshness_record(
            cls.name,
            converted=counters[cls.name]["converted"],
            failed=counters[cls.name]["errored"],
            refs=sessions,
            history_import=_newest_stamp(state, cls.name),
            reader_version=reader_version,
        )
        # #2 R6: adapter discovered sessions but every load/normalize/filter
        # produced zero records — usually a scaffold or wrong store format.
        c = counters[cls.name]
        if (
            c.get("discovered", 0) > 0
            and empty_after_parse > 0
            and not saw_nonempty_records
            and c.get("converted", 0) == 0
            and c.get("unchanged", 0) == 0
        ):
            print(
                f"  warning: {cls.name}: {c['discovered']} candidates "
                f"but parsed 0 records — adapter may not implement this store "
                f"format",
                file=sys.stderr,
            )

    if not adapters:
        # #422: a full sync also records which agents it did not run and why,
        # so Home can say "import turned off" instead of guessing.
        for skipped_name, reason in skipped_sync_adapters(config).items():
            freshness[skipped_name] = _freshness_record(
                skipped_name, converted=0, failed=0, refs=[], skipped=reason,
                history_import=_newest_stamp(state, skipped_name),
            )

    if not dry_run:
        # G-03 (#289): stamp _meta.last_sync + _counters onto the state
        # file so `llmwiki sync --status` has a canonical place to read
        # observability data. Keys are namespaced with `_` so they can't
        # collide with portable adapter::path keys (which never start
        # with `_` because adapter names are lowercase identifiers).
        # #426: persist under --force too. `--force` is meant to ignore
        # *prior* state (re-process files even when their mtime says
        # they're unchanged), not to skip recording the new run. The
        # original `not force` guard discarded every per-key state
        # update from this run plus the observability data, so
        # `sync --status` after a `--force` re-sync would silently show
        # the *previous* run's `last_sync` timestamp, and the next
        # non-force sync would re-process every file all over again.
        # #192: drop this adapter's sync.files stamps older than its
        # *durable* lookback (config, not CLI ``--since``). Notes-intake
        # adapters (``is_ai_session=False``) are not GC'd — their raw
        # copies have no sessionId ownership, so dropping stamps would
        # quarantine them on the next widen. Other sections
        # (queue/synth/quarantine/ops) are owned by save_state's unified
        # merge — GC only mutates the in-memory files map.
        for adapter_name, adapter_since in durable_lookbacks.items():
            gc_sync_files_for_lookback(state, adapter_name, adapter_since)
        if vault_root is not None:
            patched, upserted = apply_api_totals_to_raw_sessions(
                vault_root, dry_run=dry_run
            )
            if patched or upserted:
                print(
                    f"  cursor usage api: patched {patched} raw session(s), "
                    f"upserted {upserted} token stub(s)"
                )
        if vault_root is not None and usage_path(vault_root).is_file():
            from llmwiki.migrate_session_tokens import (  # noqa: I001, PLC0415 — lazy; avoid convert↔migrate cycle
                refresh_token_coverage_known,
            )

            refresh_token_coverage_known(vault_root, config)
        meta = {
            "last_sync": _utc_iso(datetime.now(UTC)),
            "version": 1,
        }
        save_state(state_file, state)
        save_sync_meta(state_file, meta=meta, counters=counters, adapters=freshness)

    print()
    print(
        f"summary: {converted} converted, {unchanged} unchanged, "
        f"{live} live, {filtered} filtered, {ignored_count} ignored, {errors} errors"
    )
    # #8/#30: break out the content filters so a large silent drop is
    # visible and the user knows which toggle re-enables ingestion.
    if excluded_headless or excluded_empty or excluded_temp or excluded_subagents:
        print(
            f"  filtered breakdown: {excluded_headless} headless "
            f"(exclude_headless), {excluded_empty} empty (exclude_empty), "
            f"{excluded_temp} temp-cwd (exclude_temp_cwd), "
            f"{excluded_subagents} subagent (include_subagents=off)"
        )
    # #192 R5: always hint how to set/change lookback (including unlimited runs).
    print(
        "hint: set sync lookback via filters.since or adapters.<name>.since "
        "in sessions config, or re-run llmwiki configure-sources"
    )
    return 1 if (errors and fail_on_errors) else 0
