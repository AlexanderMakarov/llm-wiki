"""Cursor CLI (cursor-agent) session-store adapter.

This is distinct from the Cursor *IDE* adapter (``cursor.py``), which reads the
IDE's ``workspaceStorage/state.vscdb``. The Cursor **CLI** (``cursor-agent``)
stores each chat under:

    ~/.cursor/chats/<workspace-hash>/<chat-uuid>/store.db

``store.db`` is a content-addressed blob store (git-like)::

    meta(key, value)      -- value is hex-encoded JSON: {agentId, latestRootBlobId, ...}
    blobs(id, data)       -- id = content hash; data = a JSON message OR a binary
                             protobuf "tree" node that references child blob ids

Message blobs are JSON: ``{"role": "system"|"user"|"assistant"|"tool",
"content": str|list, ...}``. They carry no timestamp/sequence field — ordering
lives in the binary tree. We recover order by reading the root tree blob
(``latestRootBlobId``) and sorting message blobs by the byte offset at which
their id first appears in the root blob's bytes. That reproduces the on-screen
conversation order (validated against real transcripts).

Fidelity notes:
- User prompts are kept **verbatim** (full content, including any ``<user_info>``
  context Cursor injects) so nothing the user typed is lost.
- System prompts and tool-result turns are dropped (noise for a knowledge wiki).
- Assistant ``reasoning`` blocks map to ``thinking`` (dropped by the shared
  renderer by default); ``text`` is kept; ``tool-call`` maps to ``tool_use``.
- Store meta ``agentId`` is injected as ``sessionId`` (never the filesystem
  stem ``store``); ``createdAt`` (unix ms) becomes an ISO ``timestamp`` so
  ``started`` / filenames reflect the real chat time (#180 smoke fix).
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llmwiki.adapters import register
from llmwiki.adapters.base import BaseAdapter, _safe_project_slug
from llmwiki.adapters.contrib.cursor_slug import cursor_workspace_slug
from llmwiki.cursor_token_events import usage_records_for_conversation
from llmwiki.cursor_token_usage import extract_cursor_usage_from_record
from llmwiki.cursor_usage_api import active_vault, usage_records_from_api_cache
from llmwiki.cursor_usage_ledger import usage_records_from_ledger_cache

# Synthetic record type injected by ``load_records`` so store-meta audit
# fields survive ``normalize_records`` / ``filter_records`` and reach
# ``is_headless_session`` + ``render_session_markdown``.
_CURSOR_CLI_META_TYPE = "cursor_cli_meta"
_AUTO_REVIEW_MODE = "auto-review"
# Store-meta ``mode`` Cursor records for ``--mode ask`` launches.
_SEARCH_MODE = "search"

# Default store-meta title Cursor writes before the user renames the chat.
# Exact store spelling plus any casefold match — not a user-assigned name (#249).
_CURSOR_PLACEHOLDER_NAME = "New Agent"

# Prefer inner ``<user_query>``; strip other XML-ish wrapper blocks entirely so
# description scoring never picks ``<user_info>`` / ``<rules>`` / etc. (#249).
_CURSOR_USER_QUERY_RE = re.compile(
    r"<user_query(?:\s[^>]*)?>(.*?)</user_query\s*>",
    re.DOTALL | re.IGNORECASE,
)
# Any other paired ``<tag>…</tag>`` block (non-greedy). Safe for description
# cleanup only — Conversation rendering does not use this hook.
_CURSOR_ANY_BLOCK_RE = re.compile(
    r"<([A-Za-z][\w:-]*)(?:\s[^>]*)?>.*?</\1\s*>",
    re.DOTALL,
)
_CURSOR_TAG_ONLY_LINE_RE = re.compile(
    r"^</?[A-Za-z][\w:-]*(?:\s[^>]*)?\s*/?>$",
)
# Cursor chat folders under ~/.cursor/chats/<ws>/<uuid>/store.db
_CURSOR_CHAT_FOLDER_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def is_auto_review(value: Any) -> bool:
    """True when an ``approvalMode`` value means auto-review (case/space-insensitive)."""
    return isinstance(value, str) and value.strip().lower() == _AUTO_REVIEW_MODE


def _looks_like_cursor_chat_folder(name: str) -> bool:
    """True when ``name`` is a Cursor chat-folder UUID (conversation_id)."""
    return bool(name and _CURSOR_CHAT_FOLDER_RE.fullmatch(name.strip()))


@register("cursor_cli", aliases=["cursor-cli"])
class CursorCliAdapter(BaseAdapter):
    """Cursor CLI (cursor-agent) — reads ~/.cursor/chats/*/*/store.db"""

    is_ai_session = True

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self._session_store_cache: Path | None = None

    @classmethod
    def default_session_store_path(cls) -> Path:
        """Resolve at call time so ``HOME`` overrides in tests apply."""
        return Path.home() / ".cursor" / "chats"

    @property
    def session_store_path(self) -> Path:  # type: ignore[override]
        if self._session_store_cache is None:
            self._session_store_cache = self.default_session_store_path()
        return self._session_store_cache

    def discover_sessions(self) -> list[Path]:
        store = Path(self.session_store_path).expanduser()
        if not store.exists():
            return []
        return sorted(store.rglob("store.db"))

    def derive_project_slug(self, path: Path) -> str:
        """Use the workspace-hash directory (first segment under chats/)."""
        store = Path(self.session_store_path).expanduser()
        try:
            rel = Path(path).relative_to(store)
        except ValueError:
            return _safe_project_slug(Path(path).parent.name)
        ws = rel.parts[0] if rel.parts else Path(path).parent.name
        return cursor_workspace_slug(ws)

    # ── non-JSONL load: parse the SQLite blob store into ordered messages ──

    @classmethod
    def read_store_meta(cls, path: Path | str) -> dict[str, Any] | None:
        """Read one ``store.db``'s launch metadata without loading its messages.

        Opens the store read-only. Returns ``None`` when no meta row decodes;
        raises ``sqlite3.Error`` when the store cannot be read.
        """
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        con.text_factory = bytes
        try:
            return cls._meta_from_connection(con)
        finally:
            con.close()

    @classmethod
    def _meta_from_connection(cls, con: sqlite3.Connection) -> dict[str, Any] | None:
        """Decode the launch metadata over an open store connection."""
        return cls._decode_store_meta(con.execute("SELECT key, value FROM meta").fetchall())

    @classmethod
    def read_audit_record(cls, path: Path | str) -> dict[str, Any] | None:
        """Return the ``cursor_cli_meta`` record of one store, without its messages."""
        return cls._audit_record_for_store(path, cls.read_store_meta(path))

    def load_records(self, path: Path) -> list[dict[str, Any]]:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        con.text_factory = bytes
        try:
            blobs = dict(con.execute("SELECT id, data FROM blobs").fetchall())
            store_meta = self._meta_from_connection(con)
        finally:
            con.close()

        json_msgs: dict[str, dict[str, Any]] = {}
        for bid, data in blobs.items():
            try:
                obj = json.loads(data.decode("utf-8"))
            except Exception:
                continue
            if isinstance(obj, dict) and ("role" in obj or "content" in obj):
                json_msgs[bid.decode()] = obj

        root_id = (store_meta or {}).get("latestRootBlobId") or None
        ordered_ids = self._order_by_tree(root_id, blobs, set(json_msgs))
        if ordered_ids:
            messages = [json_msgs[i] for i in ordered_ids if i in json_msgs]
        else:
            # Fallback: no recoverable tree — return messages in arbitrary store order.
            messages = list(json_msgs.values())
        audit = self._audit_record_for_store(path, store_meta)
        return ([audit] + messages) if audit is not None else messages

    @classmethod
    def _audit_record_for_store(
        cls, path: Path | str, store_meta: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """Build the audit record, taking a missing session id from the chat folder."""
        audit = cls._audit_record_from_store_meta(store_meta)
        # Chat-folder UUID is the conversation_id hooks / stream-json use.
        # Only treat parent as a session id when it looks like a Cursor chat
        # folder (UUID), not a pytest tmp dir holding a bare store.db (#325).
        folder_id = Path(path).parent.name.strip()
        if _looks_like_cursor_chat_folder(folder_id):
            if audit is None:
                audit = {
                    "type": _CURSOR_CLI_META_TYPE,
                    "sessionId": folder_id,
                    "slug": folder_id.split("-", 1)[0][:12],
                }
            elif isinstance(audit, dict) and not str(
                audit.get("sessionId") or ""
            ).strip():
                audit["sessionId"] = folder_id
        return audit

    @staticmethod
    def _decode_store_meta(meta_rows: list[tuple]) -> dict[str, Any] | None:
        """Decode the first hex-encoded JSON object from the store.db meta table.

        Cursor stores session launch fields (``approvalMode``, ``subagentInfo``,
        ``latestRootBlobId``, …) as hex(UTF-8 JSON) in ``meta.value``.
        """
        for _key, value in meta_rows:
            try:
                raw = value.decode() if isinstance(value, bytes) else value
                decoded = json.loads(bytes.fromhex(raw).decode("utf-8"))
                if isinstance(decoded, dict):
                    return decoded
            except Exception:
                continue
        return None

    @staticmethod
    def _audit_record_from_store_meta(
        store_meta: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Flatten useful store-meta fields into a synthetic record for convert.

        Always prefers ``agentId`` as ``sessionId`` / short ``slug`` so rendered
        frontmatter never falls back to the filesystem stem ``store``. Prefers
        ``createdAt`` (unix ms) as an ISO ``timestamp`` for ``first_record_time``.
        """
        if not store_meta:
            return None
        audit: dict[str, Any] = {"type": _CURSOR_CLI_META_TYPE}

        agent_id = store_meta.get("agentId")
        if agent_id is not None and str(agent_id).strip():
            aid = str(agent_id).strip()
            audit["sessionId"] = aid
            # First UUID segment (or first 12 chars) — readable + unique enough.
            segment = aid.split("-", 1)[0].strip()
            if segment:
                audit["slug"] = segment[:12]

        created = store_meta.get("createdAt")
        iso = _created_at_to_iso(created)
        if iso:
            audit["timestamp"] = iso

        am = store_meta.get("approvalMode")
        if am is not None and am != "":
            audit["approvalMode"] = am

        # Launch evidence for ``is_headless_session``; not written to frontmatter.
        for key in ("lastUsedModel", "mode"):
            value = store_meta.get(key)
            if isinstance(value, str) and value.strip():
                audit[key] = value.strip()

        name = store_meta.get("name")
        if name is not None and str(name).strip():
            audit["name"] = str(name).strip()

        if "subagentInfo" in store_meta and store_meta.get("subagentInfo") is not None:
            si = store_meta["subagentInfo"]
            # Presence alone marks headless. Strings / other non-dicts must not
            # be treated as mappings (``.keys()`` / ``.get`` crash — #180 smoke).
            audit["subagentInfo"] = si
            if isinstance(si, dict):
                type_name = si.get("typeName")
                if type_name:
                    audit["subagentTypeName"] = type_name

        # Only inject when we have something worth auditing / classifying /
        # identifying (sessionId, timestamp, or headless markers).
        if len(audit) == 1:
            return None
        return audit

    @staticmethod
    def _order_by_tree(
        root_id: str | None, blobs: dict, known_ids: set[str]
    ) -> list[str]:
        """Order known message ids by first byte-offset in the root tree blob."""
        if not root_id:
            return []
        root = blobs.get(root_id.encode())
        if root is None:
            return []
        hexs = root.hex()
        offsets: list[tuple[int, str]] = []
        for sid in known_ids:
            i = hexs.find(sid)
            if i >= 0:
                offsets.append((i, sid))
        offsets.sort()
        return [sid for _i, sid in offsets]

    # ── map Cursor records into the shared Claude-style schema ──

    def normalize_records(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        session_id = ""
        store_has_usage = False
        for rec in records:
            if not isinstance(rec, dict):
                continue
            # Keep the store-meta audit sentinel so headless detection and
            # frontmatter persistence still see approvalMode / subagentInfo
            # after message-role mapping.
            if rec.get("type") == _CURSOR_CLI_META_TYPE:
                out.append(rec)
                sid = rec.get("sessionId")
                if isinstance(sid, str) and sid.strip():
                    session_id = sid.strip()
                continue
            role = rec.get("role")
            if role == "user":
                content = rec.get("content")
                text = content if isinstance(content, str) else _join_text(content)
                out.append({"type": "user", "message": {"role": "user", "content": text}})
            elif role == "assistant":
                blocks = _map_assistant_blocks(rec.get("content"))
                message: dict[str, Any] = {"role": "assistant", "content": blocks}
                usage = extract_cursor_usage_from_record(rec)
                if usage:
                    message["usage"] = usage
                    store_has_usage = True
                if blocks or usage:
                    out.append({"type": "assistant", "message": message})
            # system + tool roles are intentionally dropped.
        # store.db JSON rarely carries turn usage; prefer stop-hook JSONL when
        # the store itself had none (forum 168317 / #325 Appendix A). Local IDE
        # ledger (#396) then opt-in usage API (#356).
        if not store_has_usage and session_id:
            hook_rows = usage_records_for_conversation(session_id)
            if hook_rows:
                out.extend(hook_rows)
            else:
                vault = active_vault()
                if vault is not None:
                    ledger_rows = usage_records_from_ledger_cache(session_id, vault)
                    if ledger_rows:
                        out.extend(ledger_rows)
                    else:
                        out.extend(usage_records_from_api_cache(session_id, vault))
        return out

    def is_headless_session(self, records: list[dict[str, Any]]) -> bool:
        """True for Cursor nested agents and scripted ``-p`` launches (#180, #486).

        The first matching rule decides, over the whole record list:

        1. ``subagentInfo`` present — headless (nested Task / subagent). It may
           be a dict, a string, or another non-None value; presence is enough.
        2. Non-empty ``lastUsedModel`` — interactive. Cursor writes it only
           when a prompt is submitted in the interactive UI.
        3. ``approvalMode`` auto-review, or ``mode`` ``search`` (``--mode
           ask``) — headless. Without ``lastUsedModel`` these are ``-p`` jobs.
        4. Otherwise not headless: stores that record none of these fields
           stay eligible.

        Precedence vs ``include_subagents``: Cursor nested agents are gated by
        ``exclude_headless`` (this method), not by Claude's path-based
        ``include_subagents`` filter. ``convert_all`` applies exclude_headless
        first; turning that filter off still includes these sessions.
        """
        rows = [r for r in records if isinstance(r, dict)]
        if any(r.get("subagentInfo") is not None for r in rows):
            return True
        for r in rows:
            model = r.get("lastUsedModel")
            if isinstance(model, str) and model.strip():
                return False
        return any(
            is_auto_review(r.get("approvalMode")) or r.get("mode") == _SEARCH_MODE
            for r in rows
        )

    def assigned_session_name(
        self, path: Path | str, records: list[dict[str, Any]]
    ) -> str | None:
        """Return store-meta ``name`` when it is a real assigned title (#249).

        Cursor writes the placeholder ``New Agent`` (and casefold variants) for
        unnamed chats — treat those as absent so scored user-prompt fallback
        runs. Empty / whitespace-only names are also absent.
        """
        del path
        for r in records:
            if not isinstance(r, dict) or r.get("type") != _CURSOR_CLI_META_TYPE:
                continue
            name = r.get("name")
            if not isinstance(name, str):
                continue
            cleaned = name.strip()
            if not cleaned:
                continue
            if (
                cleaned == _CURSOR_PLACEHOLDER_NAME
                or cleaned.casefold() == _CURSOR_PLACEHOLDER_NAME.casefold()
            ):
                return None
            return cleaned
        return None

    def normalize_user_prompt(self, text: str) -> str:
        """Drop Cursor XML envelope chrome before description scoring (#249).

        If ``<user_query>`` blocks exist, keep only their inner prose. Otherwise
        strip every paired ``<tag>…</tag>`` wrapper (``user_info``, ``rules``,
        ``cursor_commands``, …) and drop tag-only lines. Empty → ``""`` so the
        turn is not a description candidate. Conversation rendering is unchanged
        (this hook is description-path only).
        """
        if not text or not text.strip():
            return ""
        queries = _CURSOR_USER_QUERY_RE.findall(text)
        if queries:
            working = "\n".join(q.strip() for q in queries if q.strip())
        else:
            working = _CURSOR_ANY_BLOCK_RE.sub("", text)
        kept: list[str] = []
        for line in working.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if _CURSOR_TAG_ONLY_LINE_RE.match(stripped):
                continue
            kept.append(stripped)
        return "\n".join(kept).strip()


def _created_at_to_iso(created: Any) -> str | None:
    """Convert Cursor ``createdAt`` (unix ms, or s) to an ISO-8601 UTC string."""
    if isinstance(created, bool) or created is None:
        return None
    try:
        value = float(created)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    # Heuristic: ≥ 1e12 → milliseconds; else seconds.
    seconds = value / 1000.0 if value >= 1_000_000_000_000 else value
    try:
        ts = datetime.fromtimestamp(seconds, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None
    return ts.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _join_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = [
        b.get("text", "")
        for b in content
        if isinstance(b, dict) and b.get("type") in ("text", "reasoning")
    ]
    return "\n".join(p for p in parts if p)


def _map_assistant_blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    if not isinstance(content, list):
        return []
    blocks: list[dict[str, Any]] = []
    for b in content:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            blocks.append({"type": "text", "text": b.get("text", "")})
        elif t == "reasoning":
            blocks.append({"type": "thinking", "thinking": b.get("text", "")})
        elif t == "tool-call":
            blocks.append(
                {
                    "type": "tool_use",
                    "name": b.get("toolName", "tool"),
                    "input": b.get("args") or b.get("input") or {},
                }
            )
    return blocks
