"""A local stand-in for the Messages API, so the real CLI can run for free.

It answers each known prompt with scripted tool calls and keeps every request,
which shows exactly what the CLI put into the model's context.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self

# Replaced in tool inputs with the working directory named in the request.
PROJECT = "{project}"


@dataclass(frozen=True)
class Call:
    """One scripted tool call. ``label`` finds its result later."""

    label: str
    tool: str
    input: dict[str, str]


@dataclass
class Request:
    """One captured model request."""

    project: str
    text: str
    body: dict[str, Any] = field(repr=False)

    @property
    def tools(self) -> list[str]:
        """Names of the tools offered to the model."""
        return [str(t.get("name")) for t in self.body.get("tools") or []]


class StandInModel:
    """Serves scripted answers on localhost. Use as a context manager.

    ``plans`` maps a prompt to its turns, each a list of parallel calls. After
    the last turn, and for any unknown prompt, the model just says "done".
    """

    def __init__(self, plans: dict[str, list[list[Call]]]) -> None:
        self._plans = plans
        self._lock = threading.Lock()
        self._next_id = 0
        self._labels: dict[str, str] = {}
        self._results: dict[str, tuple[str, bool, str]] = {}
        self.requests: list[Request] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())

    @property
    def url(self) -> str:
        """Base URL to give to the client."""
        return f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self) -> Self:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def results(self, label: str) -> list[tuple[bool, str]]:
        """Return ``(is_error, text)`` of every result of the calls with ``label``."""
        with self._lock:
            return [(failed, text) for found, failed, text in self._results.values() if found == label]

    def answer(self, body: dict[str, Any]) -> bytes:
        """Record one request and return the event stream that answers it."""
        messages = body.get("messages") or []
        first = _text(messages[0]) if messages else ""
        everything = "\n".join([_text(body.get("system")), *map(_text, messages)])
        named = re.search(r"Primary working directory: (.+)", everything)
        project = named.group(1).strip() if named else ""
        turn = sum(m.get("role") == "assistant" for m in messages)
        known = [p for p in self._plans if p in first]
        turns = self._plans[max(known, key=len)] if known else []
        with self._lock:
            self.requests.append(Request(project, everything, body))
            self._keep_results(messages)
            blocks = [self._tool_use(call, project) for call in turns[turn]] if turn < len(turns) else []
            self._next_id += 1
            message_id = f"msg_{self._next_id}"
        return _event_stream(message_id, str(body.get("model")), blocks)

    def _keep_results(self, messages: list[dict[str, Any]]) -> None:
        for message in messages:
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                call_id = block.get("tool_use_id")
                if block.get("type") == "tool_result" and call_id in self._labels:
                    self._results[call_id] = (
                        self._labels[call_id], bool(block.get("is_error")), _text(block))

    def _tool_use(self, call: Call, project: str) -> dict[str, Any]:
        self._next_id += 1
        call_id = f"toolu_{self._next_id}"
        self._labels[call_id] = call.label
        given = {k: v.replace(PROJECT, project) for k, v in call.input.items()}
        return {"type": "tool_use", "id": call_id, "name": call.tool, "input": given}

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        model = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                if self.path.split("?")[0] != "/v1/messages":
                    self._send(404, b"", "text/plain")
                    return
                self._send(200, model.answer(json.loads(raw)), "text/event-stream")

            def do_GET(self) -> None:
                self._send(404, b"", "text/plain")

            do_HEAD = do_GET

            def _send(self, status: int, payload: bytes, kind: str) -> None:
                self.send_response(status)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                try:
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The run was stopped while its answer was on the way.

            def log_message(self, *_args: object) -> None:
                pass

        return Handler


def _text(part: Any) -> str:
    """Return all text inside a message, block, or list of them."""
    if isinstance(part, str):
        return part
    if isinstance(part, list):
        return "\n".join(map(_text, part))
    if isinstance(part, dict):
        return str(part["text"]) if "text" in part else _text(part.get("content"))
    return ""


def _event_stream(message_id: str, model: str, calls: list[dict[str, Any]]) -> bytes:
    events: list[tuple[str, dict[str, Any]]] = [("message_start", {"message": {
        "id": message_id, "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "usage": {"input_tokens": 1, "output_tokens": 1}}})]
    for index, block in enumerate(calls or [{"type": "text", "text": "done"}]):
        if block["type"] == "text":
            start, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        events += [
            ("content_block_start", {"index": index, "content_block": start}),
            ("content_block_delta", {"index": index, "delta": delta}),
            ("content_block_stop", {"index": index}),
        ]
    events += [
        ("message_delta", {"delta": {"stop_reason": "tool_use" if calls else "end_turn"},
                           "usage": {"output_tokens": 1}}),
        ("message_stop", {}),
    ]
    return "".join(f"event: {k}\ndata: {json.dumps({'type': k, **v})}\n\n" for k, v in events).encode()
