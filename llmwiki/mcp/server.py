"""Full MCP server for llmwiki (v0.2).

Exposes llmwiki operations as Model Context Protocol tools that any MCP
client (Claude Desktop, Claude Code, Codex, Cline, Cursor, ChatGPT desktop)
can call directly via stdio.

Production tool surface (6 tools, #196):

- `wiki_search` — unified search: ``mode=match`` (term / list_sources),
  ``mode=extract`` (question), or ``mode=filter`` (confidence / lifecycle / tag)
- `wiki_read_page(path, start_line?, start_char?)` — return a single wiki
  page; a long one comes in parts
- `wiki_health(rules?, min_refs?)` — lint JSON report plus headline totals
- `wiki_sync(dry_run?, confirm?)` — trigger a converter sync
- `wiki_export(format)` — return an AI-consumable export file
- `wiki_add(url | path | content)` — proxy for CLI ``add`` (raw + build by
  default; opt-in synthesize)

Protocol: Model Context Protocol, stdio transport, JSON-RPC 2.0.
Reference: https://modelcontextprotocol.io/

Ships as stdlib-only Python — no MCP SDK dependency.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from llmwiki import REPO_ROOT as SOURCE_ROOT
from llmwiki import __version__
from llmwiki import usage as _usage
from llmwiki.add_doc import AddError
from llmwiki.add_pipeline import run_add
from llmwiki.categories import scan_tags
from llmwiki.config_schedule import _load_sessions_config, active_vault, bind_vault
from llmwiki.lint import LintOptions, UnknownRuleError, load_pages, run_lint
from llmwiki.lint.report import render_json as render_lint_json
from llmwiki.path_names import ensure_under_root
from llmwiki.pipeline_lock import pipeline_lock
from llmwiki.queue_ops import lookup_add_operation, unknown_add_operation
from llmwiki.schema import PAGE_KINDS
from llmwiki.search import (
    DEFAULT_AGGREGATE_BUDGET,
    DEFAULT_HIT_CAP,
    DEFAULT_PAGE_CAP,
    DEFAULT_PER_FILE_CAP,
    CorpusWalkStats,
    SearchContext,
    iter_scan_files,
    iter_scanned_pages,
    read_capped,
    scan_corpus,
    search_extract,
    search_match,
)
from llmwiki.search.disclosure import (
    HITS_PER_PAGE,
    LINES_PER_HIT,
    READ_CHARS,
    SEARCH_CHARS,
    clip,
    clip_kind,
    fit_hits,
    render_read,
    shown_lines,
)
from llmwiki.search.scoring import MatchedPage
from llmwiki.vault_settings import (
    DEFAULT_MIN_REFS,
    VaultSettingsError,
    disabled_lint_rules,
    load_vault_settings,
    vault_settings_path,
)

# Test seam: assign a Path to use that vault for every read and write in
# this process. Production leaves this None so the first vault operation
# resolves ``vault.default_path`` once via :func:`active_vault`.
REPO_ROOT: Path | None = None


def _root() -> Path:
    """The one vault root for this server.

    A test that sets :data:`REPO_ROOT` binds that path. Otherwise the
    process vault (explicit bind or config) is used. State is that
    vault's ``llmwiki-state.json``.
    """
    if isinstance(REPO_ROOT, Path):
        return bind_vault(REPO_ROOT)
    return active_vault()

# Default wall-clock budget for long-running MCP tools (sync / add+build).
# Overridable per tool via ``mcp.tool_timeouts.<tool_name>`` in config.json.
_DEFAULT_MCP_TOOL_TIMEOUT_S = 120.0


def _mcp_tool_timeout(tool_name: str) -> float:
    """Return the configured timeout (seconds) for an MCP tool.

    Reads ``mcp.tool_timeouts.<tool_name>`` from the merged sessions config.
    Missing / invalid / non-positive values fall back to
    :data:`_DEFAULT_MCP_TOOL_TIMEOUT_S` (120).
    """
    cfg = _load_sessions_config()
    mcp_block = cfg.get("mcp")
    if not isinstance(mcp_block, dict):
        return _DEFAULT_MCP_TOOL_TIMEOUT_S
    timeouts = mcp_block.get("tool_timeouts")
    if not isinstance(timeouts, dict):
        return _DEFAULT_MCP_TOOL_TIMEOUT_S
    raw = timeouts.get(tool_name, _DEFAULT_MCP_TOOL_TIMEOUT_S)
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return _DEFAULT_MCP_TOOL_TIMEOUT_S
    return val if val > 0 else _DEFAULT_MCP_TOOL_TIMEOUT_S


SERVER_INFO = {
    "name": "llmwiki",
    "version": __version__,
}

PROTOCOL_VERSION = "2024-11-05"

# ─── Usage telemetry (#26) ────────────────────────────────────────────────
# Every tool call is logged locally so we can answer "is this wiki earning
# its synthesis spend?". Collection is per-process (each server owns one
# JSONL file under <root>/usage/), lock-free, and strictly best-effort —
# a telemetry failure must never break a tool call. Set the env var
# LLMWIKI_MCP_TELEMETRY=0 to opt out entirely.
TELEMETRY_ENABLED = os.environ.get(
    "LLMWIKI_MCP_TELEMETRY", "1").strip().lower() not in {"0", "false", "no", "off"}

# One recorder per content root (keyed by str so tests that repoint
# REPO_ROOT get their own isolated file).
_RECORDERS: dict[str, _usage.UsageRecorder] = {}


def _get_recorder() -> _usage.UsageRecorder | None:
    if not TELEMETRY_ENABLED:
        return None
    key = str(_root())
    rec = _RECORDERS.get(key)
    if rec is None:
        rec = _usage.UsageRecorder(_root())
        _RECORDERS[key] = rec
    return rec


# ─── Caller identity (#51) ────────────────────────────────────────────────
# Telemetry has to say *who* called, and a stdio server's own cwd doesn't
# answer that — it's wherever the process was launched, unchanged across
# every session it serves. MCP's `roots` are the client's own workspace
# directories, so we ask for them (once the client says it's initialized,
# and only if it advertised the capability) and attribute each call to them.
_CLIENT: dict[str, Any] = {"supports_roots": False, "roots": [], "pending": set(), "seq": 0}
_ROOTS_ID_PREFIX = "llmwiki-roots-"


def reset_client_state() -> None:
    _CLIENT.update({"supports_roots": False, "roots": [], "pending": set(), "seq": 0})


def client_roots() -> list[str]:
    """Workspace root URIs last reported by the client; empty until it
    answers, or forever if it doesn't speak the roots protocol."""
    return list(_CLIENT["roots"])


def pending_roots_ids() -> list[str]:
    return sorted(_CLIENT["pending"])


def request_client_roots() -> None:
    """Send a `roots/list` request. Fire-and-forget: the reply is picked up
    by the main loop whenever it arrives, and calls made before then are
    recorded as unattributed rather than blocking on the client."""
    if not _CLIENT["supports_roots"]:
        return
    _CLIENT["seq"] += 1
    req_id = f"{_ROOTS_ID_PREFIX}{_CLIENT['seq']}"
    # Supersede any outstanding request: the client only tells us roots
    # changed when the older answer is already stale, and keeping every id
    # would grow the set for the life of the session.
    _CLIENT["pending"] = {req_id}
    send({"jsonrpc": "2.0", "id": req_id, "method": "roots/list"})


def handle_client_notification(method: str) -> None:
    """Client → server notifications we act on. Everything else is ignored,
    per JSON-RPC (a notification never gets a response)."""
    if method in ("notifications/initialized", "notifications/roots/list_changed"):
        request_client_roots()


def handle_client_response(message: dict[str, Any]) -> bool:
    """Consume a reply to a server-initiated request. Returns False for an
    id we never sent, so the caller can fall through to its normal handling
    instead of silently swallowing someone else's frame."""
    req_id = message.get("id")
    if req_id not in _CLIENT["pending"]:
        return False
    _CLIENT["pending"].discard(req_id)
    result = message.get("result")
    if isinstance(result, dict):
        # An error reply (client can't or won't list roots) leaves the last
        # known roots in place — no roots is honest, a wrong guess isn't.
        _CLIENT["roots"] = [
            r["uri"] for r in result.get("roots") or []
            if isinstance(r, dict) and isinstance(r.get("uri"), str)
        ]
    return True


def _result_text(result: dict[str, Any]) -> str:
    """Concatenate the text parts of a tool result payload."""
    parts = result.get("content") or []
    return "".join(
        p.get("text", "") for p in parts if isinstance(p, dict))


def _hit_count_from_text(is_error: bool, text: str) -> int | None:
    """Best-effort result count for a JSON tool payload (already serialized
    to ``text``, so the hot path stringifies the result only once).

    A zero-hit call is the signal that matters (knowledge gap / noise).
    An error is 0 hits; a top-level list is its length; a dict exposes its
    results under one of the known list keys. A non-JSON prose payload is
    skipped without an exception-throwing parse. Anything we can't
    interpret is ``None`` (unknown, not a miss). Tools that can report
    their own exact count do so via the private ``_hits`` result key
    instead of relying on this — see ``_record_usage``."""
    if is_error:
        return 0
    stripped = text.lstrip()
    if not stripped or stripped[0] not in "[{":
        return None  # prose payload → unknown; don't pay for a failed parse
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        for key in ("matches", "results", "pages", "sources",
                    "items", "entities", "hits"):
            val = data.get(key)
            if isinstance(val, list):
                return len(val)
    return None


def _resolve_hits(result: dict[str, Any], text: str) -> int | None:
    """Prefer the exact count a tool reported out-of-band (``_hits``); fall
    back to inferring it from the serialized payload. A tool reports
    ``_hits: None`` when its empty answer is not a miss."""
    if "_hits" in result:
        return result["_hits"]
    return _hit_count_from_text(bool(result.get("isError")), text)


def _call_offset(args: dict[str, Any]) -> int:
    """How far into the results (pages) or the page (lines, then characters) a
    call started; 0 at the beginning, and for a position the tool rejects."""
    try:
        return (
            _int_arg(args, "offset", default=0, minimum=0)
            + _int_arg(args, "start_line", default=1, minimum=1) - 1
            + _int_arg(args, "start_char", default=0, minimum=0)
        )
    except ValueError:
        return 0


def _record_usage(
    name: str, args: dict[str, Any], result: dict[str, Any], duration_ms: int,
) -> None:
    # The whole body — recorder construction included — is best-effort:
    # telemetry is observability, never a failure mode for the caller.
    try:
        recorder = _get_recorder()
        if recorder is None:
            return
        text = _result_text(result)
        project, source = _usage.resolve_caller(
            args, client_roots=client_roots(), content_root=_root())
        listing = result.get("_listed")
        opened = (
            name == "wiki_read_page"
            and not result.get("isError")
            and recorder.followups.note_read(args.get("path"))
        )
        recorder.record(
            tool=name,
            query=_usage.extract_query(args),
            hits=_resolve_hits(result, text),
            resp_bytes=len(text.encode("utf-8")),
            duration_ms=duration_ms,
            caller_project=project,
            caller_source=source,
            search_listed=(
                listing is not None and recorder.followups.note_search(listing)
            ),
            opened_from_search=opened,
            offset=_call_offset(args),
        )
    except Exception:
        pass

# ─── Tool definitions ─────────────────────────────────────────────────────

#: Rendering modes for wiki_search: prose for a reader, JSON for a parser.
_SEARCH_FORMATS = ("text", "json")
_SEARCH_MODES = ("match", "extract", "filter")
_SEARCH_FILTER_BY = ("confidence", "lifecycle", "tag")
#: Added to a text result when a term of several words matches no page.
_PHRASE_MISS_HINT = (
    "Nothing matched this phrase. Phrases match literally, word for word; "
    "try one distinctive word from it."
)
_LIFECYCLE_STATES = ("draft", "reviewed", "verified", "stale", "archived")

TOOLS = [
    {
        "name": "wiki_search",
        "description": (
            "Find the user's earlier decisions, fixes, preferences, and "
            "sessions across all their projects. Use it before answering or "
            "acting when the right choice may depend on past work, even if the "
            "user does not mention a wiki. Pass `term`: text matches literally, "
            "so one distinctive word works best. Then open a hit with "
            "`wiki_read_page`. Changes nothing. A term search shows up to "
            f"{HITS_PER_PAGE} pages at a time, with {LINES_PER_HIT} matching "
            f"lines each, in at most {SEARCH_CHARS:,} characters; pass `offset` "
            "for the next ones. It stops at "
            f"{DEFAULT_PAGE_CAP} pages or {DEFAULT_HIT_CAP} matching lines. "
            "Other modes: `extract` ranks pages for a question; `filter` lists "
            "pages by confidence, lifecycle state, or tag."
        ),
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "required": [],
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": list(_SEARCH_MODES),
                    "description": (
                        "`match` (default) — term search or list sources; "
                        "`extract` — question answering; `filter` — metadata filters."
                    ),
                    "default": "match",
                },
                "term": {
                    "type": "string",
                    "description": "Match mode: literal substring (case-insensitive).",
                },
                "question": {
                    "type": "string",
                    "description": (
                        "Extract mode (or omit mode when only this is set): "
                        "natural-language question or keywords."
                    ),
                },
                "max_pages": {
                    "type": "integer",
                    "description": "Extract mode: maximum pages to return (default 5).",
                    "default": 5,
                },
                "list_sources": {
                    "type": "boolean",
                    "description": (
                        "Match mode: list raw/sessions/ metadata instead of searching "
                        "(optional `project` filter)."
                    ),
                    "default": False,
                },
                "project": {
                    "type": "string",
                    "description": "Match mode with list_sources: filter by project slug.",
                },
                "kind": {
                    "type": "string",
                    "enum": list(PAGE_KINDS),
                    "description": (
                        "Match mode: only files whose frontmatter `type` is this kind."
                    ),
                },
                "include_raw": {
                    "type": "boolean",
                    "description": "Match mode: also scan raw/sessions/ (default false).",
                    "default": False,
                },
                "format": {
                    "type": "string",
                    "enum": list(_SEARCH_FORMATS),
                    "description": "Match mode: `text` (default) or `json` payload.",
                    "default": "text",
                },
                "offset": {
                    "type": "integer",
                    "minimum": 0,
                    "description": (
                        "Match mode with `term`: number of results to skip "
                        "(default 0). The answer names the value for the next "
                        "results."
                    ),
                    "default": 0,
                },
                "filter_by": {
                    "type": "string",
                    "enum": list(_SEARCH_FILTER_BY),
                    "description": "Filter mode: confidence, lifecycle, or tag.",
                },
                "min_confidence": {
                    "type": "number",
                    "description": "Filter confidence: minimum (default 0.0).",
                    "default": 0.0,
                },
                "max_confidence": {
                    "type": "number",
                    "description": "Filter confidence: maximum (default 1.0).",
                    "default": 1.0,
                },
                "state": {
                    "type": "string",
                    "enum": list(_LIFECYCLE_STATES),
                    "description": "Filter lifecycle: required lifecycle state.",
                },
                "tag": {
                    "type": "string",
                    "description": "Filter tag: drill into one tag (omit for all tag counts).",
                },
                "min_count": {
                    "type": "integer",
                    "description": "Filter tag: minimum pages per tag (default 1).",
                    "default": 1,
                },
            },
        },
    },
    {
        "name": "wiki_read_page",
        "description": (
            "Open one page of the user's wiki, or one raw session, in full when "
            "you know its path. To find the path, use `wiki_search` first. "
            f"Changes nothing. A page over {READ_CHARS:,} characters comes in "
            "parts; each part ends with how to continue."
        ),
        "annotations": {"readOnlyHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": (
                        "Path relative to the vault, starting with `wiki/` or "
                        "`raw/`, as `wiki_search` returns it (e.g. "
                        "'wiki/sources/clever-munching-parnas.md'). Other paths, "
                        "such as `docs/`, are read from the llmwiki install."
                    ),
                },
                "start_line": {
                    "type": "integer",
                    "minimum": 1,
                    "description": (
                        "First line to return (default 1), such as a line "
                        "number shown by `wiki_search`."
                    ),
                    "default": 1,
                },
                "start_char": {
                    "type": "integer",
                    "minimum": 0,
                    "description": (
                        "Characters to skip in `start_line` (default 0). "
                        "Needed only when an answer stopped inside a very "
                        "long line."
                    ),
                    "default": 0,
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "wiki_health",
        "description": (
            "Run every registered quality check over the wiki and return the "
            "same JSON report `llmwiki lint --json` prints, plus `totals` "
            "(wiki_pages, sources, pending_candidates). Rules the vault "
            "switches off in llmwiki.json are skipped and named in "
            "`disabled_rules`; `ran` names the checks that produced the report."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "rules": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Run only these checks by name (a comma-separated "
                        "string is also accepted). Default: all of them. An "
                        "unrecognised name is an error, not a silent skip."
                    ),
                },
                "min_refs": {
                    "type": "integer",
                    "description": (
                        "How many distinct source pages must name a wikilink "
                        "target before an unresolved link to it counts as "
                        f"broken. Default: {DEFAULT_MIN_REFS}, the same "
                        "threshold the candidate harvest uses. Lowering it "
                        "reports more broken links."
                    ),
                },
            },
        },
    },
    {
        "name": "wiki_sync",
        "description": (
            "Run the session-transcript converter to pull in any new sessions "
            "from the agent's session store into raw/sessions/. Returns the "
            "converter's summary line. Defaults to dry-run; pass confirm=true "
            "to actually write."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                # #sec-12 (#556): default to dry_run=true so an MCP client
                # can't silently mutate raw/ on a misclick / hallucinated
                # tool call. Pass `confirm: true` to actually write.
                "dry_run": {
                    "type": "boolean",
                    "description": (
                        "If true (default), preview without writing. Set "
                        "false ONLY together with confirm=true."
                    ),
                    "default": True,
                },
                "confirm": {
                    "type": "boolean",
                    "description": (
                        "Required to actually write. Without confirm=true "
                        "the call always runs as a dry-run regardless of "
                        "dry_run."
                    ),
                    "default": False,
                },
            },
        },
    },
    {
        "name": "wiki_export",
        "description": (
            "Dump the entire wiki in a machine-readable format for AI agents. "
            "Returns the requested format as text. Use 'llms-txt' for the "
            "short llms.txt index, 'llms-full-txt' for the flattened content "
            "dump, 'jsonld' for the schema.org JSON-LD graph, 'sitemap' for "
            "the sitemap.xml, or 'list' to list every available export."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "format": {
                    "type": "string",
                    "enum": ["llms-txt", "llms-full-txt", "jsonld", "sitemap", "rss", "manifest", "list"],
                    "description": "Which export format to return.",
                },
            },
            "required": ["format"],
        },
    },
    # #37 A3 / #273: proxy for CLI ``llmwiki add`` — same defaults and
    # shared ``run_add`` orchestration (raw + site build; synth opt-in).
    {
        "name": "wiki_add",
        "description": (
            "Proxy for CLI `llmwiki add`: convert one source and write under "
            "the resolved vault's raw/docs/, then rebuild the site. By default "
            "does NOT synthesize wiki source pages — pass synthesize=true to "
            "opt in (mirrors `--synthesize`). Pass no_build=true to skip the "
            "site rebuild (mirrors `--no-build`). Long documents may become "
            "multiple raw pieces via the shared add chunker (~7k chars). "
            "To start an add, exactly one of url, path, or content is "
            "required. content uses "
            "the piped-text path (frontmatter source: piped), not a temp file. "
            "Use the user's named path/URL/text — do not reconstruct input "
            "from existing wiki pages unless the user asked. "
            "Runs under a wall-clock budget (mcp.tool_timeouts.wiki_add, "
            "default 120s) and holds the vault pipeline lock while it works, "
            "so a large source or synthesize=true can exceed it. On timeout "
            "the call returns pending JSON (isError false, status running, "
            "operation_id, retry_safe false) and the add keeps running in "
            "the background. Poll wiki_add with that operation_id alone — "
            "do not read the filesystem — instead of retrying blindly. The "
            "message still names wiki_search, raw/docs/, and "
            "mcp.tool_timeouts.wiki_add. Pass operation_id with no url, "
            "path, or content to read running, done, or error."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation_id": {
                    "type": "string",
                    "description": (
                        "Read one add instead of starting one. Pass this "
                        "alone (no url, path, or content). On timeout, poll "
                        "wiki_add with the operation_id from the pending "
                        "JSON instead of reading the filesystem."
                    ),
                },
                "url": {
                    "type": "string",
                    "description": "http(s) URL to fetch and convert.",
                },
                "path": {
                    "type": "string",
                    "description": "Local file or folder path to convert.",
                },
                "content": {
                    "type": "string",
                    "description": (
                        "Literal markdown/text (piped provenance; same as "
                        "CLI `llmwiki add -`)."
                    ),
                },
                "title": {
                    "type": "string",
                    "description": "Override title derivation.",
                },
                "project": {
                    "type": "string",
                    "description": "Group under raw/docs/<project>/ instead of the doc's own slug.",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Extra frontmatter tags.",
                },
                "note": {
                    "type": "string",
                    "description": "Blockquote note prepended to the document body.",
                },
                "synthesize": {
                    "type": "boolean",
                    "description": (
                        "Opt in to synthesize wiki pages after add "
                        "(default false; mirrors CLI --synthesize)."
                    ),
                    "default": False,
                },
                "no_build": {
                    "type": "boolean",
                    "description": (
                        "Skip the site rebuild after add "
                        "(default false; mirrors CLI --no-build)."
                    ),
                    "default": False,
                },
            },
        },
    },
]


# ─── Tool implementations ─────────────────────────────────────────────────


# #482: top-level directories the MCP read-page tool is allowed to
# return content from. Anything outside this set is rejected even
# though it lives under REPO_ROOT — e.g. .git/, .env, .venv/, the
# state files (.llmwiki-state.json contains absolute paths to every
# Claude session file → host directory listing leak), and dotfiles
# in general. README, CHANGELOG, CONTRIBUTING are allowed by name
# because they're the documentation surface every consumer expects.
_READ_PAGE_ALLOWED_DIRS: tuple[str, ...] = (
    "wiki", "raw", "docs", "examples", "site",
)
_READ_PAGE_ALLOWED_ROOT_FILES: frozenset[str] = frozenset({
    "README.md", "CHANGELOG.md", "CONTRIBUTING.md",
    "LICENSE", "LICENSE.md",
})


def _safe_path(rel: str) -> Path | None:
    """Resolve a user-supplied path relative to REPO_ROOT and refuse if it
    escapes the repo (path traversal guard)."""
    if not rel:
        return None
    head = Path(rel).parts[0] if Path(rel).parts else ""
    base = _root() if head in {"wiki", "raw"} else SOURCE_ROOT
    try:
        return ensure_under_root(base / rel, base)
    except (OSError, ValueError):
        return None


def _is_read_page_allowed(p: Path) -> bool:
    """#482: restrict `tool_wiki_read_page` to a documented surface.

    The path-traversal guard in `_safe_path` only checks the file is
    *under* REPO_ROOT. That still leaks every dotfile, the .git
    directory, the state files, and node_modules. Apply an explicit
    allowlist on top — the docs surface, plus the user's wiki/raw
    content. Anything else is silently a "not found".
    """
    try:
        rel_parts = p.resolve().relative_to(SOURCE_ROOT.resolve()).parts
    except ValueError:
        try:
            rel_parts = p.resolve().relative_to(_root().resolve()).parts
        except ValueError:
            return False
    if not rel_parts:
        return False
    if any(part.startswith(".") for part in rel_parts):
        return False
    head = rel_parts[0]
    # Top-level allowlisted directory?
    if head in _READ_PAGE_ALLOWED_DIRS:
        return True
    # Single allowlisted file at the root?
    if len(rel_parts) == 1 and head in _READ_PAGE_ALLOWED_ROOT_FILES:
        return True
    return False


# Output / scan caps — single source of truth is ``llmwiki.search`` (#197).
# Module-level aliases stay so #483 / safety tests can monkeypatch these names
# without redefining the numeric literals.
_SEARCH_HIT_CAP = DEFAULT_HIT_CAP

# A page rendered without any body line still costs one output row, so the
# matching-line cap alone does not bound the response. Cap the pages too.
_SEARCH_PAGE_CAP = DEFAULT_PAGE_CAP

# #483: per-file + aggregate byte caps for wiki_search / wiki_query.
# Without these, a single large file (e.g. a 100MB Obsidian transcript
# with embedded video, or a malicious user-supplied .md) gets fully
# read into memory by every MCP call. Hit/page caps above bound output
# only — the loop still read every byte of every file. Cap inputs
# explicitly so the worst-case is bounded regardless of corpus shape.
_MCP_SCAN_PER_FILE_BYTES = DEFAULT_PER_FILE_CAP
_MCP_SCAN_AGGREGATE_BYTES = DEFAULT_AGGREGATE_BUDGET


def _read_capped(p: Path, *, remaining_budget: int) -> tuple[str, int]:
    """Read up to min(per-file cap, remaining_budget) bytes of `p`.

    Thin wrapper over :func:`llmwiki.search.read_capped` that reads the
    monkeypatchable module-level caps. Returns (text, bytes_consumed).
    ``bytes_consumed == 0`` signals the file was skipped entirely.
    """
    return read_capped(
        p,
        remaining_budget=remaining_budget,
        per_file_cap=_MCP_SCAN_PER_FILE_BYTES,
    )


def _iter_scan_files(
    roots: Iterable[Path], *, cold_storage_root: Path | None = None
) -> Iterator[Path]:
    """Yield every ``.md`` file under the given roots as one flat sequence.

    Kept as a named export for tests; delegates to
    :func:`llmwiki.search.iter_scan_files`.
    """
    return iter_scan_files(roots, cold_storage_root=cold_storage_root)


def _wiki_search_extract(args: dict[str, Any]) -> dict[str, Any]:
    """Extract-mode search: scan → engine → render (#197).

    Equal scores order by ``(-score, rel_path)`` via the shared engine
    (deterministic tiebreak; previously filesystem insertion order).
    """
    question = (args.get("question") or "").strip()
    max_pages = int(args.get("max_pages", 5))
    if not question:
        return _err("question is required")

    wiki = _root() / "wiki"
    if not wiki.exists():
        return _ok(
            "wiki/ does not exist yet — run `llmwiki init` and `/wiki-sync` first"
        )

    index = (wiki / "index.md").read_text(encoding="utf-8") if (wiki / "index.md").exists() else ""
    overview = (wiki / "overview.md").read_text(encoding="utf-8") if (wiki / "overview.md").exists() else ""

    scan = scan_corpus(
        [wiki],
        content_root=_root(),
        cold_storage_root=wiki,
        per_file_cap=_MCP_SCAN_PER_FILE_BYTES,
        aggregate_budget=_MCP_SCAN_AGGREGATE_BYTES,
    )
    top = search_extract(scan.pages, [question], max_pages=max_pages).get(
        question, []
    )

    out = [f"# Query: {question}\n"]
    if not top:
        out.append("No matching pages found.\n")
        out.append("\n## wiki/index.md\n\n" + index[:1500])
    else:
        for hit in top:
            out.append(f"## `{hit.rel_path}` (score: {hit.score:.1f})\n")
            out.append(hit.snippet)
            out.append("")
    out.append("---\n")
    out.append("## Overview context\n")
    out.append(overview[:1000] if overview else "(no overview.md)")

    # Report the exact matched-page count to telemetry out-of-band (#26):
    # deriving it from the prose above is unreliable because a page body
    # can contain a line shaped like a result heading. `_hits` is stripped
    # before the result is sent to the client.
    result = _ok("\n".join(out))
    result["_hits"] = len(top)
    result["_listed"] = _usage.SearchListing(tuple(hit.rel_path for hit in top))
    return result


def tool_wiki_search(args: dict[str, Any]) -> dict[str, Any]:
    """Dispatch unified wiki_search by mode (#196)."""
    question = (args.get("question") or "").strip()
    mode = str(args.get("mode") or "").strip().lower()
    if question and (not mode or mode == "extract"):
        return _wiki_search_extract(args)
    if not mode:
        mode = "match"
    if mode == "extract":
        return _wiki_search_extract(args)
    if mode == "filter":
        filter_by = str(args.get("filter_by") or "").strip().lower()
        if filter_by == "confidence":
            return _wiki_search_filter_confidence(args)
        if filter_by == "lifecycle":
            return _wiki_search_filter_lifecycle(args)
        if filter_by == "tag":
            return _wiki_search_filter_tag(args)
        return _err(
            "filter_by is required for mode=filter "
            f"(expected one of {list(_SEARCH_FILTER_BY)})"
        )
    if mode == "match":
        if bool(args.get("list_sources")):
            return _wiki_search_list_sources(args)
        return _wiki_search_match(args)
    return _err(f"unknown mode {mode!r} (expected one of {_SEARCH_MODES})")


def _is_phrase(term: str) -> bool:
    """True when ``term`` holds several words; bare punctuation is not a word."""
    return sum(any(ch.isalnum() for ch in part) for part in term.split()) > 1


def _int_arg(args: dict[str, Any], name: str, *, default: int, minimum: int) -> int:
    """Read an optional whole-number argument. Raises ``ValueError`` on any other value."""
    value = args.get(name)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be a whole number, {minimum} or more")
    return value


def _wiki_search_match(args: dict[str, Any]) -> dict[str, Any]:
    """Search wiki pages (and optionally raw sessions) for a literal term.

    Results are page-level: ``path — title [kind]`` with the first matching
    lines indented beneath it. One answer holds a short page of results
    (:mod:`llmwiki.search.disclosure`); ``offset`` skips to later ones.
    Pages whose title or path matches the term sort above pages that match
    only in the body, and each group sorts by path so repeated calls return
    the same order. A title/path match with no body hit still returns its
    page.

    ``include_raw`` selects the corpora to scan; ``kind`` filters on
    frontmatter ``type`` within whatever is scanned. They compose:
    ``kind="source"`` with ``include_raw`` returns wiki source pages and
    the raw session files behind them (raw sessions carry
    ``type: source``), while a kind no raw file declares simply gets no
    contribution from the raw corpus.

    ``format="json"`` returns the same result as a machine-readable
    payload for callers that parse rather than read.

    Completeness is reported explicitly: ``truncated`` when output caps
    dropped matches, ``budget_exhausted`` when the scan stopped short of
    the corpus because the byte budget ran out (#483).

    Implementation is scan → engine → render (#197); single-term contract
    is the N=1 case of the multi-query engine.
    """
    term = (args.get("term") or "").strip()
    kind = str(args.get("kind") or "").strip().lower()
    include_raw = bool(args.get("include_raw", False))
    fmt = str(args.get("format") or "text").strip().lower()
    if not term:
        return _err("term is required")
    if fmt not in _SEARCH_FORMATS:
        return _err(f"unknown format {fmt!r} (expected one of {_SEARCH_FORMATS})")
    if kind and kind not in PAGE_KINDS:
        return _err(f"unknown kind {kind!r} (expected one of {list(PAGE_KINDS)})")
    try:
        offset = _int_arg(args, "offset", default=0, minimum=0)
    except ValueError as exc:
        return _err(str(exc))

    wiki_root = _root() / "wiki"
    roots = [wiki_root]
    if include_raw:
        roots.append(_root() / "raw" / "sessions")

    # Stream the walk into the engine so match-mode caps can stop disk I/O
    # early (pre-#197 behaviour). Extract mode still materialises — ranking
    # needs the full readable corpus.
    walk_stats = CorpusWalkStats()
    match_result = search_match(
        iter_scanned_pages(
            roots,
            content_root=_root(),
            cold_storage_root=wiki_root,
            per_file_cap=_MCP_SCAN_PER_FILE_BYTES,
            aggregate_budget=_MCP_SCAN_AGGREGATE_BYTES,
            stats=walk_stats,
        ),
        [term],
        kind=kind,
        page_cap=_SEARCH_PAGE_CAP,
        hit_cap=_SEARCH_HIT_CAP,
    )[term]
    pages = match_result.pages
    total = len(pages)
    past_end = 0 < total <= offset
    budget_exhausted = walk_stats.budget_exhausted
    total_is_minimum = match_result.truncated or budget_exhausted

    def render_json(hits: Sequence[MatchedPage], next_offset: int | None) -> str:
        rows = []
        for pg in hits:
            lines, more = shown_lines(pg, term)
            rows.append({
                "path": pg.rel_path,
                "title": clip(pg.title),
                "kind": clip_kind(pg.kind),
                "name_match": pg.name_match,
                "lines": [
                    {"line": ln.number, "text": ln.text}
                    | ({"start_char": ln.start_char} if ln.start_char else {})
                    for ln in lines
                ],
                "more_lines": more,
            })
        # Indentation and ASCII escapes would spend the answer's budget.
        return json.dumps({
            "term": clip(term),
            "kind": kind or None,
            "include_raw": include_raw,
            "total_pages": total,
            "total_is_minimum": total_is_minimum,
            "offset": offset,
            "next_offset": next_offset,
            "pages": rows,
            "truncated": match_result.truncated,
            "budget_exhausted": budget_exhausted,
            "skipped_oversize_files": walk_stats.skipped_oversize,
        }, indent=0, ensure_ascii=False)

    def render_text(hits: Sequence[MatchedPage], next_offset: int | None) -> str:
        scope = f" (kind: {kind})" if kind else ""
        out = [f"{total} page(s) matching {clip(term)!r}{scope}:", ""]
        for pg in hits:
            header = f"{pg.rel_path} — {clip(pg.title)}" if pg.title else pg.rel_path
            out.append(f"{header} [{clip_kind(pg.kind)}]" if pg.kind else header)
            lines, more = shown_lines(pg, term)
            for ln in lines:
                deep = f" (start_char={ln.start_char})" if ln.start_char else ""
                out.append(f"  :{ln.number}{deep}: {ln.text}")
            if more:
                # Past the engine's line cap a page's own lines may be cut too.
                least = " or more" if match_result.truncated else ""
                noun = "line" if more == 1 and not least else "lines"
                out.append(f"  +{more}{least} {'' if least else 'more '}matching {noun}")
            out.append("")
        count = f"at least {total}" if total_is_minimum else str(total)
        if past_end:
            out.append(f"No more results. This search matched {count} page(s).")
        elif hits and (offset or next_offset is not None or total_is_minimum):
            showing = f"Showing {offset + 1}–{offset + len(hits)} of {count} pages."
            if next_offset is not None:
                showing += f" For more, repeat this search with offset={next_offset}."
            out.append(showing)
        if total_is_minimum:
            out.append("The search stopped at its limits, so more pages may match.")
        if hits:
            out.append(
                "Open a result with wiki_read_page; pass start_line to begin "
                "at a line shown above, with start_char where one is given."
            )
        if not total and _is_phrase(term):
            out.append(_PHRASE_MISS_HINT)
        out.append(f"truncated: {str(match_result.truncated).lower()}")
        # A scan that ran out of budget never reached the rest of the
        # corpus — say so instead of implying the result is complete.
        out.append(f"budget_exhausted: {str(budget_exhausted).lower()}")
        # #483: surface the skipped-oversize count so callers know we didn't
        # silently miss content from huge files.
        out.append(f"skipped_oversize_files: {walk_stats.skipped_oversize}")
        return "\n".join(out)

    answer, hits = fit_hits(
        pages, offset=offset, render=render_json if fmt == "json" else render_text
    )
    result = _ok(answer)

    # `hits` is one number across the whole persisted usage series, so keep
    # it in the unit that series already uses: result rows returned. Every
    # row is a matching line, except a page matched by name alone, which
    # renders as its header (#26). Paging past the end is not a miss.
    result["_hits"] = None if past_end else sum(
        min(len(pg.lines), LINES_PER_HIT) or 1 for pg in hits
    )
    result["_listed"] = _usage.SearchListing(
        paths=tuple(pg.rel_path for pg in hits),
        search=(term.lower(), kind, include_raw),
        offset=offset,
    )
    return result


def _wiki_search_list_sources(args: dict[str, Any]) -> dict[str, Any]:
    project_filter = args.get("project")
    raw_sessions = _root() / "raw" / "sessions"
    if not raw_sessions.exists():
        return _ok(json.dumps([], indent=2))
    out = []
    for p in sorted(raw_sessions.rglob("*.md")):
        project = p.parent.name
        if project_filter and project_filter not in project:
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        out.append(
            {
                "path": str(p.relative_to(_root())),
                "project": project,
                "filename": p.name,
                "size_bytes": size,
            }
        )
    return _ok(json.dumps(out, indent=2))


def tool_wiki_read_page(args: dict[str, Any]) -> dict[str, Any]:
    """Return one readable page, or one part of it when it is long."""
    rel = args.get("path")
    if not rel:
        return _err("path is required")
    p = _safe_path(rel)
    if p is None:
        return _err(f"path escapes repo root: {rel!r}")
    # #482: restrict to documented allowlist (wiki/, raw/, docs/,
    # examples/, site/, plus README/CHANGELOG/etc. at the root).
    # Reject .git/, .env, .llmwiki-state.json, node_modules, etc.
    # even though they live under REPO_ROOT.
    if not _is_read_page_allowed(p):
        return _err(
            f"path is outside the readable surface: {rel!r}. "
            f"Allowed: {', '.join(_READ_PAGE_ALLOWED_DIRS)}/, "
            f"plus {', '.join(sorted(_READ_PAGE_ALLOWED_ROOT_FILES))} at the root."
        )
    if not p.exists():
        return _err(f"path does not exist: {rel}")
    if not p.is_file():
        return _err(f"path is not a file: {rel}")
    try:
        start_line = _int_arg(args, "start_line", default=1, minimum=1)
        start_char = _int_arg(args, "start_char", default=0, minimum=0)
    except ValueError as exc:
        return _err(str(exc))
    try:
        content = p.read_text(encoding="utf-8")
    except OSError as e:
        return _err(f"read error: {e}")
    try:
        return _ok(render_read(content, start_line=start_line, start_char=start_char))
    except ValueError as exc:
        return _err(str(exc))


def _lint_rule_selection(args: dict[str, Any]) -> list[str] | None:
    """Normalise the ``rules`` argument to the list ``run_lint`` expects.

    Accepts the CLI's comma-separated string as well as a JSON array, so a
    client can pass ``"link_integrity,orphan_pages"`` or
    ``["link_integrity", "orphan_pages"]`` and get the same run.
    """
    raw = args.get("rules")
    if raw is None:
        return None
    names = raw.split(",") if isinstance(raw, str) else list(raw)
    selected = [str(name).strip() for name in names if str(name).strip()]
    return selected or None


def _health_totals(wiki: Path, pages: dict[str, Any]) -> dict[str, int]:
    """Headline wiki counts for wiki_health totals (#196)."""
    wiki_pages = len(pages)
    sources = sum(
        1 for page in pages.values()
        if str(page["meta"].get("type", "")).strip().lower() == "source"
    )
    sources_dir = wiki / "sources"
    if sources_dir.is_dir():
        disk_sources = sum(
            1 for p in sources_dir.rglob("*.md") if p.name != "_context.md"
        )
        sources = max(sources, disk_sources)
    candidates_dir = wiki / "candidates"
    pending_candidates = 0
    if candidates_dir.is_dir():
        pending_candidates = sum(
            1 for p in candidates_dir.glob("*.md") if p.name != "_context.md"
        )
    return {
        "wiki_pages": wiki_pages,
        "sources": sources,
        "pending_candidates": pending_candidates,
    }


def tool_wiki_health(args: dict[str, Any]) -> dict[str, Any]:
    """Run the registered lint rules over the vault's wiki/ (#150).

    Parity, not resemblance: this is `load_pages` + `run_lint` + `render_json`
    — byte-for-byte the payload `llmwiki lint --json` prints for the same
    vault, including the rules the vault switched off in `llmwiki.json`. An
    agent and a person must not be working from two accounts of one wiki.
    """
    root = _root()
    wiki = root / "wiki"
    if not wiki.is_dir():
        return _err("wiki/ does not exist")

    # Read the opt-out declaration before anything can print a result: a
    # settings file nobody can parse might be switching every check off, so
    # reporting the vault as clean would be a guess dressed up as a result.
    try:
        disabled = disabled_lint_rules(load_vault_settings(root))
    except VaultSettingsError as exc:
        return _err(f"error: {exc}")

    try:
        min_refs = int(args.get("min_refs", DEFAULT_MIN_REFS))
    except (TypeError, ValueError):
        return _err(f"error: min_refs must be an integer, got {args.get('min_refs')!r}")
    # Same range the CLI flag enforces: below 1 the suppression gate
    # (`0 < n_refs < min_refs`) silently behaves like 1, so accepting it
    # would answer a threshold the caller did not ask for.
    if min_refs < 1:
        return _err(f"error: min_refs must be at least 1, got {min_refs}")

    pages = load_pages(wiki)
    try:
        outcome = run_lint(
            pages,
            selected=_lint_rule_selection(args),
            disabled=disabled,
            options=LintOptions(
                min_refs=min_refs,
                content_root=root,
                search_context=SearchContext(content_root=root),
            ),
        )
    except UnknownRuleError as exc:
        # Name the file when the bad name came from it — the reader is
        # editing a declaration, not passing `rules`.
        origin = (f"{vault_settings_path(root)}: "
                  if any(name in disabled for name in exc.unknown) else "")
        return _err(f"error: {origin}{exc}")

    payload = render_lint_json(outcome, len(pages))
    payload["totals"] = _health_totals(wiki, pages)
    return _ok(json.dumps(payload, indent=2))


def tool_wiki_sync(args: dict[str, Any]) -> dict[str, Any]:
    # #sec-12 (#556): default to dry_run=true. Real writes require BOTH
    # dry_run=false AND confirm=true. Either flag missing = dry-run.
    dry_run = bool(args.get("dry_run", True))
    confirm = bool(args.get("confirm", False))
    if not dry_run and not confirm:
        # Caller asked for live sync without confirmation — downgrade to
        # dry-run + tell them why. Better than silently mutating raw/.
        dry_run = True
    cmd = [sys.executable, "-m", "llmwiki", "sync"]
    if dry_run:
        cmd.append("--dry-run")
    # #py-h1 (#582): capture_output=True buffers all stdout in RAM. A
    # very chatty sync (thousands of sessions) can blow past the
    # 1 GB-ish ceiling Python can hold + grow before OOM-killing.
    # Stream stdout via Popen + readline, capping the captured tail
    # to a fixed byte budget so the MCP response stays bounded.
    OUTPUT_CAP_BYTES = 256 * 1024  # 256 KB tail in the response
    captured: list[str] = []
    captured_bytes = 0
    truncated = False
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=str(SOURCE_ROOT),
        )
        # Read line-by-line so a hung child doesn't block forever — the
        # outer try wraps a configurable timeout via proc.wait below.
        assert proc.stdout is not None
        timeout_s = _mcp_tool_timeout("wiki_sync")
        deadline = time.time() + timeout_s
        for line in proc.stdout:
            if captured_bytes < OUTPUT_CAP_BYTES:
                captured.append(line)
                captured_bytes += len(line)
            else:
                truncated = True
            if time.time() > deadline:
                proc.kill()
                return _err(f"sync timed out after {timeout_s:.0f}s")
        proc.wait(timeout=max(0.1, deadline - time.time()))
    except subprocess.TimeoutExpired:
        try:
            proc.kill()  # type: ignore[name-defined]
        except Exception:
            pass
        return _err(f"sync timed out after {_mcp_tool_timeout('wiki_sync'):.0f}s")
    except (OSError, subprocess.SubprocessError) as e:
        return _err(f"sync failed: {e}")
    output = "".join(captured)
    if truncated:
        output += f"\n[output truncated at {OUTPUT_CAP_BYTES // 1024} KB]"
    return _ok(output or "(no output)")


def tool_wiki_export(args: dict[str, Any]) -> dict[str, Any]:
    """Return one of the AI-consumable export files (v0.4)."""
    fmt = args.get("format")
    site_dir = _root() / "site"

    if fmt == "list":
        candidates = [
            "llms.txt",
            "llms-full.txt",
            "graph.jsonld",
            "sitemap.xml",
            "rss.xml",
            "robots.txt",
            "ai-readme.md",
            "manifest.json",
            "search-index.json",
        ]
        out = []
        for name in candidates:
            p = site_dir / name
            if p.exists():
                out.append({"format": name, "size_bytes": p.stat().st_size, "url": name})
        return _ok(json.dumps(out, indent=2))

    mapping = {
        "llms-txt": "llms.txt",
        "llms-full-txt": "llms-full.txt",
        "jsonld": "graph.jsonld",
        "sitemap": "sitemap.xml",
        "rss": "rss.xml",
        "manifest": "manifest.json",
    }
    filename = mapping.get(fmt)
    if not filename:
        return _err(f"unknown format: {fmt}. Valid: {sorted(mapping.keys())} + 'list'")
    p = site_dir / filename
    if not p.exists():
        return _err(f"{filename} does not exist. Run 'llmwiki build' first.")
    try:
        content = p.read_text(encoding="utf-8")
    except OSError as e:
        return _err(f"read error: {e}")
    # Cap response size at 200 KB to keep MCP responses sane
    if len(content) > 200 * 1024:
        content = content[: 200 * 1024] + f"\n\n…(truncated at 200 KB; full file is {p.stat().st_size} bytes at /{filename})"
    return _ok(content)


def _lock_holder_suffix(exc: Exception) -> str:
    """`` (pid N)`` when the lock error names its holder, else ``""``."""
    marker = "held by pid "
    msg = str(exc)
    if marker not in msg:
        return ""
    pid = msg.split(marker, 1)[1].split(")", 1)[0].strip()
    return f" (pid {pid})" if pid else ""


def tool_wiki_add(args: dict[str, Any]) -> dict[str, Any]:
    """Proxy for CLI ``llmwiki add`` via shared :func:`run_add` (#273 / #37 A3).

    Defaults match the CLI: write raw doc(s) and rebuild the site; synthesize
    only when ``synthesize`` is true. ``content`` uses the piped-text path
    (``source: piped``) — no tempfile. Progress lines go to ``run_add``'s
    ``messages`` list via a silent writer so they never corrupt JSON-RPC
    stdout. Wall-clock budget: ``mcp.tool_timeouts.wiki_add`` (default 120s).
    The operation id is minted before the worker starts and passed as
    ``task_id``. On timeout the call returns pending JSON (``isError`` false)
    and the add keeps running under ``pipeline_lock`` (#286, #306). Poll
    ``wiki_add`` with that ``operation_id`` alone — no lock, no filesystem
    read. A call that blocks on another run's lock fails inside the same
    budget with a distinct lock error and no operation id. When the doc
    lands but only the post-add site build fails, an in-budget call returns
    success with a warning (``build_failed``); genuine add failures stay
    ``isError`` prose.
    """

    operation_id_arg = str(args.get("operation_id") or "").strip()
    url = (args.get("url") or "").strip()
    path = (args.get("path") or "").strip()
    content = args.get("content") or ""
    provided = [v for v in (url, path, content) if v]
    if operation_id_arg and provided:
        return _err(
            "pass operation_id alone to poll an add, or exactly one of "
            "url, path, or content to start one"
        )
    if operation_id_arg:
        return _poll_wiki_add(operation_id_arg)
    if len(provided) != 1:
        return _err(
            "exactly one of url, path, or content is required "
            f"(got {len(provided)})"
        )

    title = args.get("title")
    project = args.get("project")
    tags = tuple(args.get("tags") or ())
    note = args.get("note")
    synthesize = bool(args.get("synthesize", False))
    no_build = bool(args.get("no_build", False))

    docs_dir = _root() / "raw" / "docs"
    if content:
        sources = ["-"]
        stdin_text: str | None = content if isinstance(content, str) else str(content)
    else:
        sources = [url or path]
        stdin_text = None

    timeout_s = _mcp_tool_timeout("wiki_add")
    # Minted in the parent so the timeout payload names this add even when
    # ``run_add`` has not returned (including when it is stubbed).
    operation_id = f"add-sync-{int(time.time() * 1000)}"

    # The lock wait gets a slice of the tool budget, not pipeline_lock's own
    # 300s default: a call that blocks on another run's lock must fail with
    # the lock error below, not sit past the budget and come back wearing the
    # timeout message of an add it never started. Kept under the budget so the
    # lock wait loses to nothing — the outer ``fut.result`` timeout fires at
    # exactly ``timeout_s`` and would otherwise win the race every time.
    lock_timeout_s = timeout_s * 0.9

    def _do_add() -> dict[str, Any]:
        # Silent writer: accumulate in result["messages"]; keep stdout clean.
        with pipeline_lock(_root(), timeout=lock_timeout_s):
            return run_add(
                sources,
                docs_dir,
                vault_root=_root(),
                title=title,
                project=project,
                tags=tags,
                note=note,
                synthesize=synthesize,
                build=not no_build,
                stdin_text=stdin_text,
                writer=lambda _line: None,
                task_id=operation_id,
            )

    # Not a context manager: ``__exit__`` is ``shutdown(wait=True)``, which
    # joins the worker and makes the timeout return wait for the very add it
    # gave up on (#286). ``wait=False`` returns within the budget; the worker
    # runs on and keeps ``pipeline_lock`` until it finishes. The process still
    # joins that worker at interpreter exit (``concurrent.futures.thread``
    # registers an atexit hook for its non-daemon threads), so a server told
    # to shut down after a timeout lingers for the rest of the add —
    # deliberate, so an in-flight add is never killed mid-write and left as a
    # half-written vault behind a stale lock directory.
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        fut = pool.submit(_do_add)
        try:
            result = fut.result(timeout=timeout_s)
        except concurrent.futures.TimeoutError:
            return _ok(json.dumps({
                "status": "running",
                "operation_id": operation_id,
                "retry_safe": False,
                "message": (
                    f"add exceeded its {timeout_s:.0f}s budget and is still "
                    "running in the background — it holds the vault pipeline "
                    "lock until it finishes and may still write the doc. Do not "
                    "retry blindly: check whether it landed (wiki_search for the "
                    "title, or look under raw/docs/) before adding the same "
                    "source again, or you get a duplicate or a lock conflict. "
                    "Raise mcp.tool_timeouts.wiki_add in config.json for large "
                    "sources or when synthesize is on."
                ),
            }, indent=2))
        except AddError as exc:
            return _err(str(exc))
        except RuntimeError as exc:
            # pipeline_lock gave up waiting: another llmwiki run owns the
            # vault. Nothing of this add ran, so say that instead of the
            # timeout text above, which claims a background add is writing.
            return _err(
                "another llmwiki run holds the vault pipeline lock"
                f"{_lock_holder_suffix(exc)} and this add never started — an "
                "earlier add may still be finishing. Verify whether the doc "
                "landed (wiki_search for the title, or look under raw/docs/) "
                "before retrying, and remove the lock directory named in "
                f"the underlying error if no llmwiki process is running: {exc}"
            )
    finally:
        pool.shutdown(wait=False)

    msgs = [m for m in (result.get("messages") or []) if m]
    # Genuine add/synth failure: non-zero exit that is not solely build_failed.
    if result["errors"] or (
        result.get("exit_code") and not result.get("build_failed")
    ):
        detail = "; ".join(result["errors"]) if result["errors"] else (
            "; ".join(msgs) if msgs else (
                f"add failed with exit_code {result.get('exit_code')}"
            )
        )
        return _err(detail)

    written_rel = [str(p.relative_to(_root())) for p in result["written"]]
    warnings = list(result["warnings"])
    if result.get("build_failed"):
        warnings.append(
            "site build failed after add; raw doc(s) were written — "
            "run `llmwiki build` to retry"
        )
        for m in msgs:
            if "site build failed" in m and m not in warnings:
                warnings.append(m)
    payload = {
        "written": written_rel,
        "titles": result["titles"],
        "warnings": warnings,
        "operation_id": result.get("task_id") or operation_id,
    }
    out = _ok(json.dumps(payload, indent=2))
    out["_hits"] = len(written_rel)
    return out


def _poll_wiki_add(operation_id: str) -> dict[str, Any]:
    """Read one add row. Does not take ``pipeline_lock`` or stat the vault."""
    view = lookup_add_operation(operation_id)
    if view is None:
        return _err(json.dumps(unknown_add_operation(operation_id), indent=2))
    return _ok(json.dumps(view, indent=2))


def _ok(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _err(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def _wiki_search_filter_confidence(args: dict[str, Any]) -> dict[str, Any]:
    """List pages filtered by confidence score range (v1.0 · #159)."""

    min_c = float(args.get("min_confidence", 0.0))
    max_c = float(args.get("max_confidence", 1.0))

    wiki = _root() / "wiki"
    pages = load_pages(wiki)

    results: list[dict[str, Any]] = []
    for rel, page in pages.items():
        conf_raw = page["meta"].get("confidence", "")
        if not conf_raw:
            continue
        try:
            conf = float(conf_raw)
        except (ValueError, TypeError):
            continue
        if min_c <= conf <= max_c:
            results.append({
                "path": rel,
                "title": page["meta"].get("title", ""),
                "confidence": conf,
                "lifecycle": page["meta"].get("lifecycle", ""),
            })

    results.sort(key=lambda r: r["confidence"])
    text = f"{len(results)} pages with confidence in [{min_c}, {max_c}]:\n\n"
    for r in results[:50]:
        text += f"  {r['confidence']:.2f}  {r['path']}  — {r['title']}\n"
    if len(results) > 50:
        text += f"\n  ... and {len(results) - 50} more\n"
    return _ok(text)


def _wiki_search_filter_lifecycle(args: dict[str, Any]) -> dict[str, Any]:
    """List pages filtered by lifecycle state (v1.0 · #159)."""

    state = (args.get("state") or "").strip().lower()
    if not state:
        return _err("state is required")

    wiki = _root() / "wiki"
    pages = load_pages(wiki)

    matches = [
        (rel, page["meta"].get("title", ""), page["meta"].get("last_updated", ""))
        for rel, page in pages.items()
        if page["meta"].get("lifecycle", "").lower() == state
    ]
    matches.sort(key=lambda m: m[2], reverse=True)

    text = f"{len(matches)} pages in lifecycle '{state}':\n\n"
    for rel, title, updated in matches[:50]:
        text += f"  {updated}  {rel}  — {title}\n"
    if len(matches) > 50:
        text += f"\n  ... and {len(matches) - 50} more\n"
    return _ok(text)


    return _ok(text)


def _wiki_search_filter_tag(args: dict[str, Any]) -> dict[str, Any]:
    """Browse tags / categories (v1.0 · #159)."""

    tag = (args.get("tag") or "").strip().lower()
    min_count = int(args.get("min_count", 1))

    wiki = _root() / "wiki"
    pages = load_pages(wiki)
    tags = scan_tags(pages)

    if tag:
        page_rels = tags.get(tag, [])
        text = f"{len(page_rels)} pages tagged '{tag}':\n\n"
        for rel in page_rels[:50]:
            title = pages[rel]["meta"].get("title", "")
            text += f"  {rel}  — {title}\n"
        return _ok(text)

    # List all tags with counts
    filtered = [(t, len(pgs)) for t, pgs in tags.items() if len(pgs) >= min_count]
    filtered.sort(key=lambda x: x[1], reverse=True)

    text = f"{len(filtered)} tags with >= {min_count} pages:\n\n"
    for t, count in filtered[:100]:
        text += f"  {count:4d}  {t}\n"
    return _ok(text)


TOOL_IMPLS = {
    "wiki_search": tool_wiki_search,
    "wiki_read_page": tool_wiki_read_page,
    "wiki_health": tool_wiki_health,
    "wiki_sync": tool_wiki_sync,
    "wiki_export": tool_wiki_export,
    "wiki_add": tool_wiki_add,
}


# ─── JSON-RPC plumbing ────────────────────────────────────────────────────


def handle_initialize(params: dict[str, Any]) -> dict[str, Any]:
    # Note the roots capability but don't use it yet — the spec allows
    # server-initiated requests only after `notifications/initialized`.
    caps = params.get("capabilities") or {}
    _CLIENT["supports_roots"] = isinstance(caps, dict) and isinstance(
        caps.get("roots"), dict)
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "serverInfo": SERVER_INFO,
        "capabilities": {"tools": {}},
    }


def handle_tools_list(params: dict[str, Any]) -> dict[str, Any]:
    return {"tools": TOOLS}


def handle_tools_call(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    args = params.get("arguments", {}) or {}
    impl = TOOL_IMPLS.get(name)
    if impl is None:
        return _err(f"Unknown tool: {name}")
    start = time.perf_counter()
    try:
        result = impl(args)
    except Exception as e:
        result = _err(f"Internal error in {name}: {e}")
    duration_ms = int((time.perf_counter() - start) * 1000)
    _record_usage(name, args, result, duration_ms)
    # Private telemetry channels — never leak them to the client.
    result.pop("_hits", None)
    result.pop("_listed", None)
    return result


HANDLERS = {
    "initialize": handle_initialize,
    "tools/list": handle_tools_list,
    "tools/call": handle_tools_call,
}


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


def main() -> int:
    """Run the MCP server on stdin/stdout."""
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                send(error_response(None, -32700, "Parse error"))
                continue

            method = req.get("method", "")
            req_id = req.get("id")
            params = req.get("params", {}) or {}

            # A frame with no method is a reply to something *we* asked for
            # (`roots/list`), not a request — answering it with an error
            # would corrupt the client's request/response bookkeeping.
            if not method:
                if handle_client_response(req) or "result" in req or "error" in req:
                    # Ours, or a reply to a request we've since superseded —
                    # either way a response frame never earns an error back:
                    # the client would read it as the reply to its next call.
                    continue
                if req_id is None:
                    continue
                send(error_response(req_id, -32600, "Invalid Request"))
                continue

            handler = HANDLERS.get(method)
            if handler is None:
                if req_id is None:
                    handle_client_notification(method)
                    continue  # notifications don't get a response
                send(error_response(req_id, -32601, f"Method not found: {method}"))
                continue

            try:
                result = handler(params)
            except Exception as e:
                send(error_response(req_id, -32603, f"Internal error: {e}"))
                continue

            if req_id is not None:
                send({"jsonrpc": "2.0", "id": req_id, "result": result})
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        sys.stderr.write(f"MCP server error: {e}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
