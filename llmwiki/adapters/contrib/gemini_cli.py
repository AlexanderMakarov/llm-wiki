"""Gemini adapter — Antigravity CLI (``agy``) and Gemini CLI conversations.

Both tools keep their data under ``~/.gemini`` and count as one agent.

Antigravity CLI writes one step per line to
``antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl``.
Title, workspace and parent live in ``antigravity-cli/conversation_summaries.db``.

Gemini CLI writes ``tmp/<project>/chats/session-*.jsonl`` as an edit log that has
to be replayed; older releases wrote one ``session-*.json`` document. Sub-agents
sit in ``chats/<parent-id>/``. Neither form marks scripted (``gemini -p``) runs.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import deque
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from llmwiki.adapters import register
from llmwiki.adapters.base import BaseAdapter
from llmwiki.adapters.settings import adapter_block
from llmwiki.path_names import path_segment

_META = "gemini_meta"
_AGY_TRANSCRIPT = "transcript_full.jsonl"
_AGY_GLOB = f"antigravity-cli/brain/*/.system_generated/logs/{_AGY_TRANSCRIPT}"
_AGY_DEFAULT_PROJECT = "antigravity-cli"
_GEMINI_DEFAULT_PROJECT = "gemini-cli"
#: The only step types that carry conversation; the rest is tool output or notices.
_AGY_TURNS = frozenset({"USER_INPUT", "PLANNER_RESPONSE"})
_DB_TIMEOUT_SECONDS = 2.0

_USER_REQUEST_RE = re.compile(r"<USER_REQUEST>(.*)</USER_REQUEST>", re.DOTALL)
_SYSTEM_PROMPT_RE = re.compile(r"\bcontent=(.*?)\s*(?:</SYSTEM_MESSAGE>\s*)?\Z", re.DOTALL)
_RESULT_TIMES_RE = re.compile(r"\A(?:(?:Created|Completed) At: [^\n]*(?:\n|\Z))+")
_PROJECT_HASH_RE = re.compile(r"[0-9a-f]{64}")
_WINDOWS_DRIVE_RE = re.compile(r"/[A-Za-z]:")
_GEMINI_CONTEXT_TAGS = ("<session_context>", "<hook_context>")


@register("gemini_cli")
class GeminiCliAdapter(BaseAdapter):
    """Gemini — reads Antigravity CLI and Gemini CLI sessions in ~/.gemini"""

    #: Version 1 stamped Antigravity files it could not read.
    reader_version = 2

    @classmethod
    def default_roots(cls) -> list[Path]:
        """``~/.gemini``, plus the store under ``GEMINI_CLI_HOME`` when it is set."""
        roots = [Path.home() / ".gemini"]
        override = os.environ.get("GEMINI_CLI_HOME")
        if override:
            extra = Path(override).expanduser() / ".gemini"
            if extra not in roots:
                roots.append(extra)
        return roots

    def __init__(self, config: dict[str, Any] | None = None):
        super().__init__(config)
        paths = adapter_block(self.config, "gemini_cli").get("roots") or []
        self._configured_roots = [Path(p).expanduser() for p in paths]

    @property
    def session_store_path(self) -> list[Path]:  # type: ignore[override]
        """Configured roots, else the default ones."""
        return self._configured_roots or self.default_roots()

    # ── discovery ──────────────────────────────────────────────────────

    def discover_sessions(self) -> list[Path]:
        """Conversation files of both tools; histories, logs and copies never match."""
        found: list[Path] = []
        for root in self.session_store_path:
            found.extend(sorted(root.glob(_AGY_GLOB)))
            found.extend(sorted(root.glob("tmp/*/chats/session-*.jsonl")))
            # Gemini CLI copies an old .json into a .jsonl twin when it is resumed.
            found.extend(
                p
                for p in sorted(root.glob("tmp/*/chats/session-*.json"))
                if not p.with_suffix(".jsonl").exists()
            )
            found.extend(sorted(root.glob("tmp/*/chats/*/*.jsonl")))
        return list(dict.fromkeys(found))

    def derive_project_slug(self, path: Path | str) -> str:
        """Slug of the folder the tool worked in."""
        path = Path(path)
        if _is_agy(path):
            return _folder_slug(_agy_summary(path)["cwd"]) or _AGY_DEFAULT_PROJECT
        slug = _folder_slug(_gemini_project_root(path))
        if slug:
            return slug
        project_dir = _gemini_project_dir(path)
        if project_dir is None or _PROJECT_HASH_RE.fullmatch(project_dir.name):
            return _GEMINI_DEFAULT_PROJECT
        return _folder_slug(project_dir.name) or _GEMINI_DEFAULT_PROJECT

    def is_subagent(self, path: Path | str) -> bool:
        """True for a conversation another conversation started."""
        path = Path(path)
        if _is_agy(path):
            return bool(_agy_summary(path)["parent"])
        return _gemini_parent_id(path) != ""

    # ── loading ────────────────────────────────────────────────────────

    def load_records(self, path: Path | str) -> list[dict[str, Any]]:
        """Native records after one leading metadata record; empty when unreadable."""
        path = Path(path)
        if path.suffix == ".json":
            native = _read_json_document(path)
        else:
            native = super().load_records(path)
        if not native:
            return []
        if _is_agy(path):
            meta = {"agy": True, "id": _agy_id(path), **_agy_summary(path)}
        else:
            meta = {
                "agy": False,
                "id": path.stem,
                "cwd": _gemini_project_root(path),
                "parent": _gemini_parent_id(path),
            }
        return [{"type": _META, **meta}, *native]

    def holds_no_conversation(self, records: list[dict[str, Any]]) -> bool:
        """True for a recognised file in which nobody has said anything yet."""
        if not records:
            return False
        meta, *native = records
        if meta.get("agy"):
            known = all("step_index" in r and isinstance(r.get("type"), str) for r in native)
            return known and not any(r["type"] in _AGY_TURNS for r in native)
        session, messages, _undone = _replay(native)
        return bool(session.get("sessionId")) and all(
            m.get("type") in ("info", "warning", "error")
            or (m.get("type") == "user" and _is_gemini_context(m))
            for m in messages
        )

    # ── normalization ──────────────────────────────────────────────────

    def normalize_records(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Translate either native format into the shared Claude-style records."""
        if not records or records[0].get("type") != _META:
            return []
        meta, *native = records
        if meta["agy"]:
            title, started = meta["title"], ""
            turns = _agy_turns(native, is_subagent=bool(meta["parent"]))
            session_id = meta["id"]
        else:
            session, messages, undone = _replay(native)
            title, started = session.get("summary"), session.get("startTime")
            turns = _gemini_turns(messages, undone)
            session_id = str(session.get("sessionId") or meta["id"])
        if not turns:
            return []
        init = {
            "type": "init",
            "sessionId": session_id,
            "slug": (meta["parent"] or session_id)[:8],
            "cwd": meta["cwd"],
            "timestamp": started,
            "assignedName": title if isinstance(title, str) else "",
            "scripted": bool(meta.get("scripted")),
        }
        if meta["parent"]:
            init["subagentId"] = session_id[:8]
        return [init, *turns]

    def is_headless_session(self, records: list[dict[str, Any]]) -> bool:
        """True for ``agy -p`` runs and the sub-agents they start.

        Gemini CLI stores scripted and hands-on sessions identically, so its
        conversations are never classified as headless.
        """
        return any(r.get("type") == "init" and r.get("scripted") is True for r in records)

    def assigned_session_name(
        self, path: Path | str, records: list[dict[str, Any]]
    ) -> str | None:
        """Title the tool saved for the conversation, if any."""
        del path
        return next((r["assignedName"] for r in records if r.get("assignedName")), None)


def _folder_slug(cwd: str) -> str:
    """Slug of a working folder's own name, or an empty string."""
    leaf = cwd.replace("\\", "/").rstrip("/").rpartition("/")[2]
    return path_segment(leaf.lower().replace(" ", "-")).lstrip(".")


# ── shared record builders ─────────────────────────────────────────────


def _user_turn(text: str, timestamp: Any) -> dict[str, Any]:
    return {
        "type": "user",
        "timestamp": timestamp,
        "message": {"role": "user", "content": text},
    }


def _tool_result(call_id: str, text: str, *, is_error: bool, timestamp: Any) -> dict[str, Any]:
    block = {
        "type": "tool_result",
        "tool_use_id": call_id,
        "content": text,
        "is_error": is_error,
    }
    return {
        "type": "user",
        "timestamp": timestamp,
        "message": {"role": "user", "content": [block]},
    }


def _assistant_turn(
    *,
    message_id: str,
    timestamp: Any,
    model: Any,
    blocks: list[dict[str, Any]],
    usage: dict[str, int] | None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": blocks}
    if message_id:
        message["id"] = message_id
    if isinstance(model, str) and model:
        message["model"] = model
    if usage:
        message["usage"] = usage
    return {"type": "assistant", "timestamp": timestamp, "message": message}


def _count(value: Any) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def _usage(*, fresh: int, cached: int, output: int) -> dict[str, int] | None:
    """Shared usage fields, or ``None`` when the tool recorded nothing."""
    if not (fresh or cached or output):
        return None
    return {
        "input_tokens": fresh,
        "cache_read_input_tokens": cached,
        "output_tokens": output,
    }


# ── Antigravity CLI ────────────────────────────────────────────────────


def _is_agy(path: Path) -> bool:
    return path.name == _AGY_TRANSCRIPT


def _agy_id(path: Path) -> str:
    return path.parents[2].name


def _agy_summary(path: Path) -> dict[str, Any]:
    """Folder, title, parent and scripted flag of one conversation.

    An unreadable database or missing row leaves every field empty: the
    transcript alone is still worth importing.
    """
    summary: dict[str, Any] = {"cwd": "", "title": "", "parent": "", "scripted": False}
    if len(path.parents) < 5:
        return summary
    db = path.parents[4] / "conversation_summaries.db"
    if not db.is_file():
        return summary
    query = (
        "SELECT workspace_uris, title, parent_conversation_id, non_top_level "
        "FROM conversation_summaries WHERE conversation_id = ?"
    )
    try:
        uri = f"{db.absolute().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=_DB_TIMEOUT_SECONDS)) as con:
            row = con.execute(query, (_agy_id(path),)).fetchone()
            if row is None:
                return summary
            summary.update(cwd=_first_folder(row[0]), title=row[1] or "", parent=row[2] or "")
            # A sub-agent carries the same flag as a scripted run, so only the
            # conversation at the top of the chain tells the two apart.
            seen: set[str] = set()
            while row is not None and row[2] and row[2] not in seen:
                seen.add(row[2])
                row = con.execute(query, (row[2],)).fetchone()
            summary["scripted"] = row is not None and not row[2] and row[3] == 1
    except sqlite3.Error:
        pass
    return summary


def _first_folder(workspace_uris: Any) -> str:
    """Path of the first ``file://`` URI in the JSON list the database stores."""
    try:
        uris = json.loads(workspace_uris or "[]")
    except (TypeError, ValueError):
        return ""
    for uri in uris if isinstance(uris, list) else []:
        if isinstance(uri, str) and uri.startswith("file://"):
            folder = unquote(urlsplit(uri).path)
            return folder[1:] if _WINDOWS_DRIVE_RE.match(folder) else folder
    return ""


def _agy_turns(steps: list[dict[str, Any]], *, is_subagent: bool) -> list[dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    pending: deque[str] = deque()
    for step in steps:
        kind, when = step.get("type"), step.get("created_at")
        content = step.get("content")
        text = content if isinstance(content, str) else ""
        if kind == "USER_INPUT":
            request = _USER_REQUEST_RE.search(text)
            prompt = (request.group(1) if request else text).strip()
            if prompt:
                turns.append(_user_turn(prompt, when))
        elif kind == "SYSTEM_MESSAGE" and is_subagent and not turns:
            task = _SYSTEM_PROMPT_RE.search(text)
            if task and task.group(1):
                turns.append(_user_turn(task.group(1), when))
        elif kind == "PLANNER_RESPONSE":
            message_id = str(step.get("response_id") or "")
            calls = _dicts(step.get("tool_calls"))
            # Results carry no call id; they follow their calls in order.
            pending = deque(f"{message_id or step.get('step_index')}-{i}" for i in range(len(calls)))
            blocks = _text_blocks(step.get("thinking"), text)
            blocks += [
                _tool_use(call_id, call.get("name"), call.get("args"))
                for call_id, call in zip(pending, calls, strict=True)
            ]
            turns.append(
                _assistant_turn(
                    message_id=message_id,
                    timestamp=when,
                    model=step.get("model"),
                    blocks=blocks,
                    usage=_usage(
                        fresh=_count(step.get("input_tokens")),
                        cached=_count(step.get("cache_read_tokens")),
                        output=_count(step.get("output_tokens")),
                    ),
                )
            )
        elif kind == "GENERIC" and pending:
            turns.append(
                _tool_result(
                    pending.popleft(),
                    _RESULT_TIMES_RE.sub("", text) or str(step.get("error") or ""),
                    is_error=step.get("status") in ("ERROR", "INVALID"),
                    timestamp=when,
                )
            )
    return turns


def _text_blocks(thinking: Any, text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    if isinstance(thinking, str) and thinking.strip():
        blocks.append({"type": "thinking", "thinking": thinking})
    if text.strip():
        blocks.append({"type": "text", "text": text})
    return blocks


def _tool_use(call_id: str, name: Any, args: Any) -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": call_id,
        "name": str(name or "tool"),
        "input": args if isinstance(args, dict) else {},
    }


# ── Gemini CLI ─────────────────────────────────────────────────────────


def _gemini_parent_id(path: Path) -> str:
    """Id of the conversation that started this one, or an empty string."""
    in_parent_folder = path.parent.parent.name == "chats" and path.parent.name != "chats"
    return path.parent.name if in_parent_folder else ""


def _gemini_project_dir(path: Path) -> Path | None:
    chats = path.parent.parent if _gemini_parent_id(path) else path.parent
    return chats.parent if chats.name == "chats" else None


def _gemini_project_root(path: Path) -> str:
    """Folder recorded in ``.project_root``, or an empty string."""
    project_dir = _gemini_project_dir(path)
    if project_dir is None:
        return ""
    try:
        return (project_dir / ".project_root").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def _read_json_document(path: Path) -> list[dict[str, Any]]:
    try:
        document = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except ValueError:
        return []
    return [document] if isinstance(document, dict) else []


def _replay(
    records: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply Gemini CLI's edit log.

    Returns the session metadata, the messages that remain, and the replies the
    user undid. The last group no longer shows, but its tokens were spent.
    """
    session: dict[str, Any] = {}
    messages: dict[str, dict[str, Any]] = {}
    undone: dict[str, dict[str, Any]] = {}

    def remove(ids: Iterable[str]) -> None:
        for message_id in list(ids):
            message = messages.pop(message_id, None)
            if message and message.get("type") == "gemini":
                undone[message_id] = message

    def add(message: Any) -> None:
        if isinstance(message, dict) and isinstance(message.get("id"), str):
            messages[message["id"]] = dict(message)

    def merge(fields: dict[str, Any]) -> None:
        replacement = fields.get("messages")
        if isinstance(replacement, list):
            remove(messages)
            for message in replacement:
                add(message)
        session.update({k: v for k, v in fields.items() if k != "messages"})

    for record in records:
        rewind, patch, changes = (record.get(k) for k in ("$rewindTo", "$patch", "$set"))
        if isinstance(rewind, str):
            ids = list(messages)
            remove(ids[ids.index(rewind):] if rewind in messages else ids)
        elif isinstance(patch, dict):
            for update in [patch, *_dicts(patch.get("updates"))]:
                _update_message(messages, update)
            remove(_strings(patch.get("removeIds")))
            order = [i for i in _strings(patch.get("orderIds")) if i in messages]
            for message_id in dict.fromkeys(order):
                messages[message_id] = messages.pop(message_id)
        elif "id" in record:
            add(record)
        elif isinstance(changes, dict):
            merge(changes)
        elif "sessionId" in record:
            merge(record)
    kept = [m for i, m in undone.items() if i not in messages]
    return session, list(messages.values()), kept


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _strings(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _update_message(messages: dict[str, dict[str, Any]], update: dict[str, Any]) -> None:
    message = messages.get(str(update.get("id")))
    if message is None:
        return
    if update.get("content") is not None:
        message["content"] = update["content"]
    results = {str(c.get("id")): c["result"] for c in _dicts(update.get("toolCalls")) if "result" in c}
    message["toolCalls"] = [
        {**call, "result": results[str(call.get("id"))]} if str(call.get("id")) in results else call
        for call in _dicts(message.get("toolCalls"))
    ]


def _gemini_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        content = [content]
    return "".join(p["text"] for p in _dicts(content) if isinstance(p.get("text"), str))


def _is_gemini_context(message: dict[str, Any]) -> bool:
    return _gemini_text(message.get("content")).lstrip().startswith(_GEMINI_CONTEXT_TAGS)


def _gemini_turns(
    messages: list[dict[str, Any]], undone: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    for reply in undone:
        usage = _gemini_usage(reply)
        if usage:
            turns.append(
                _assistant_turn(
                    message_id=reply["id"],
                    timestamp=reply.get("timestamp"),
                    model=reply.get("model"),
                    blocks=[],
                    usage=usage,
                )
            )
    for message in messages:
        when = message.get("timestamp")
        if message.get("type") == "user":
            # displayContent is what the user typed, before @file expansion.
            prompt = _gemini_text(message.get("displayContent")) or _gemini_text(
                message.get("content")
            )
            if prompt.strip() and not _is_gemini_context(message):
                turns.append(_user_turn(prompt.strip(), when))
        elif message.get("type") == "gemini":
            calls = _dicts(message.get("toolCalls"))
            thoughts = "\n\n".join(
                f"{t.get('subject') or ''}\n{t.get('description') or ''}".strip()
                for t in _dicts(message.get("thoughts"))
            )
            blocks = _text_blocks(thoughts, _gemini_text(message.get("content")))
            blocks += [_tool_use(str(c.get("id") or ""), c.get("name"), c.get("args")) for c in calls]
            turns.append(
                _assistant_turn(
                    message_id=message["id"],
                    timestamp=when,
                    model=message.get("model"),
                    blocks=blocks,
                    usage=_gemini_usage(message),
                )
            )
            turns.extend(
                _tool_result(
                    str(call.get("id") or ""),
                    _gemini_result_text(call),
                    is_error=call.get("status") in ("error", "cancelled"),
                    timestamp=call.get("timestamp") or when,
                )
                for call in calls
                if call.get("result") is not None
            )
    return turns


def _gemini_usage(message: dict[str, Any]) -> dict[str, int] | None:
    tokens = message.get("tokens")
    if not isinstance(tokens, dict):
        return None
    cached = _count(tokens.get("cached"))
    return _usage(
        # ``input`` is the whole prompt, cached part included.
        fresh=max(_count(tokens.get("input")) - cached, 0) + _count(tokens.get("tool")),
        cached=cached,
        output=_count(tokens.get("output")) + _count(tokens.get("thoughts")),
    )


def _gemini_result_text(call: dict[str, Any]) -> str:
    result = call.get("result")
    if isinstance(result, str):
        return result
    out: list[str] = []
    for part in _dicts(result):
        wrapper = part.get("functionResponse")
        response = wrapper.get("response") if isinstance(wrapper, dict) else None
        # A result may bundle the answers of sibling calls.
        if isinstance(wrapper, dict) and wrapper.get("id") not in (None, call.get("id")):
            continue
        if isinstance(response, dict):
            out.append(str(response.get("output") or response.get("error") or ""))
        elif isinstance(part.get("text"), str):
            out.append(part["text"])
    return "\n".join(out)
