"""Non-streaming text synthesis over the Chat Completions protocol."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import threading
import time
import urllib.parse
from contextlib import suppress
from typing import Any

from llmwiki.synth.base import (
    OLLAMA_BUDGET,
    SESSION_BODY_SEND_CAP_CHARS,
    BackendConfigurationError,
    BackendUsageLimitError,
    BaseSynthesizer,
    load_body_budget_config,
    page_timeout_seconds,
    resolve_usable_body_chars,
    split_prompt_template,
    usage_limit_from_text,
)
from llmwiki.synth.ollama import _render_prompt


class CompletionError(RuntimeError):
    """A safe diagnostic. Response bodies may contain private prompts."""


def _endpoint(url: str) -> urllib.parse.SplitResult:
    try:
        parsed = urllib.parse.urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise CompletionError("Check synthesis.openai_compatible.base_url.") from None
    # Vault text is private even without a token. Keep cleartext on the same machine.
    local = host in {"localhost", "127.0.0.1", "::1"}
    if (
        not host
        or port == 0
        or parsed.username is not None
        or parsed.scheme not in ({"http", "https"} if local else {"https"})
        or not url.isascii()
        or any(c in url for c in "?#\\")
        or not all(32 < ord(c) < 127 for c in url)
    ):
        raise CompletionError(
            "Set synthesis.openai_compatible.base_url to an HTTPS API root "
            "without credentials or query parameters (HTTP only on loopback)."
        )
    return parsed


def _token_count(usage: Any) -> int | None:
    if not isinstance(usage, dict):
        return None
    total = usage.get("total_tokens")
    if type(total) is int and total >= 0:
        return total
    parts = [usage.get(k) for k in ("prompt_tokens", "completion_tokens")]
    # reasoning_tokens is a breakdown of completion_tokens, already included.
    if all(type(n) is int and n >= 0 for n in parts):
        return sum(parts)
    return None


class _NoDiscovery(CompletionError):
    """The server is reachable but does not expose a model list."""


def _interrupt_read(sock: socket.socket) -> None:
    # HTTPResponse can retain the socket after HTTPConnection drops it.
    # Interrupt even a buffered read that keeps receiving a byte at a time.
    with suppress(OSError):
        # Interrupt the transport without changing a TLS wrapper's state.
        socket.socket.shutdown(sock, socket.SHUT_RDWR)


def _has_quota_message(error: Any) -> bool:
    if not isinstance(error, dict):
        return False
    for field in ("code", "type", "message"):
        value = error.get(field)
        if isinstance(value, str) and usage_limit_from_text(value):
            return True
    return False


def _quota_exhausted(status: int, data: bytes) -> bool:
    if status == 402:
        return True
    if status not in (400, 403, 429):
        return False
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError):
        return False
    # Validation errors can contain the entire user prompt under detail/input.
    # Inspect only explicit error fields, including batched provider responses.
    for item in payload if isinstance(payload, list) else [payload]:
        if not isinstance(item, dict):
            continue
        nested = item.get("error")
        if isinstance(nested, str) and usage_limit_from_text(nested):
            return True
        if _has_quota_message(item) or _has_quota_message(nested):
            return True
    return False


def _read_error(response: http.client.HTTPResponse) -> tuple[str | None, bytes]:
    """Keep the status and received bytes even when the error stream breaks."""
    data = bytearray()
    try:
        while len(data) < 65536:
            part = response.read1(65536 - len(data))
            if not part:
                # Do not retry a rate limit on a short body.
                return (None if response.length else response.getheader("Retry-After")), bytes(data)
            data.extend(part)
    except http.client.IncompleteRead as exc:
        data.extend(exc.partial)
    except (OSError, http.client.HTTPException):
        pass
    return None, bytes(data)


class OpenAICompatibleSynthesizer(BaseSynthesizer):
    name = "openai_compatible"

    def __init__(self, cfg: dict[str, Any] | None):
        section = ((cfg or {}).get("synthesis") or {}).get(self.name)
        self._section = section if isinstance(section, dict) else {}
        model = self._section.get("model")
        self.model = model.strip() if isinstance(model, str) else ""
        self.timeout = self._section.get("timeout", 180)
        self._budget = load_body_budget_config(self._section, self.name)
        self.discovery_note = ""
        self._reason = ""
        self._lock = threading.Lock()
        self._sockets: set[socket.socket] = set()
        self._cancelled = threading.Event()
        self.reset_usage()

    def reset_usage(self) -> None:
        with self._lock:
            self._tokens: int | None = None

    def take_usage(self) -> tuple[int | None, None]:
        with self._lock:
            return self._tokens, None

    def usable_body_chars(self) -> int:
        return resolve_usable_body_chars(self._budget, budget_class=OLLAMA_BUDGET)

    def kill_in_flight(self) -> int:
        with self._lock:
            # Include requests still connecting or waiting for Retry-After.
            self._cancelled.set()
            self._cancelled = threading.Event()
            sockets = tuple(self._sockets)
        for sock in sockets:
            _interrupt_read(sock)
        return len(sockets)

    def _exchange(
        self,
        endpoint: urllib.parse.SplitResult,
        path: str,
        body: bytes | None,
        headers: dict[str, str],
        seconds: float,
        deadline: float,
        cancelled: threading.Event,
    ) -> tuple[int, str | None, bytes]:
        secure = endpoint.scheme == "https"
        connect = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        port = endpoint.port or (443 if secure else 80)
        conn = connect(endpoint.hostname, port, timeout=seconds)
        try:
            conn.connect()
            sock = conn.sock
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            alarm = threading.Timer(remaining, _interrupt_read, args=(sock,))
            with self._lock:
                if cancelled.is_set():
                    raise CompletionError("Request cancelled.")
                self._sockets.add(sock)
            try:
                alarm.start()
                conn.request("GET" if body is None else "POST", endpoint.path.rstrip("/") + path, body, headers)
                with conn.getresponse() as response:
                    status = response.status
                    if not 200 <= status < 300:
                        retry, data = _read_error(response)
                        return status, retry, data
                    data = response.read()
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    return status, None, data
            except (OSError, http.client.HTTPException):
                # The deadline alarm can wake getresponse/read with an EOF or reset.
                if time.monotonic() >= deadline:
                    raise TimeoutError from None
                raise
            finally:
                with self._lock:
                    self._sockets.discard(sock)
                alarm.cancel()
        finally:
            conn.close()

    def _request(
        self, path: str, payload: dict[str, Any] | None = None, timeout: float | None = None
    ) -> dict[str, Any]:
        url = self._section.get("base_url")
        if not self.model or not isinstance(url, str):
            raise CompletionError("Set synthesis.openai_compatible.base_url and model.")
        endpoint = _endpoint(url)
        seconds = self.timeout if timeout is None else timeout
        if any(type(t) not in (int, float) or not 0 < t <= 86400 for t in (self.timeout, seconds)):
            raise CompletionError(
                "Set synthesis.openai_compatible.timeout between 0 and 86400 seconds (exclusive of zero)."
            )
        if payload is None:
            seconds = min(seconds, self.timeout)
        headers = {"Accept": "application/json"}
        if "api_key_env" in self._section:
            key = self._section["api_key_env"]
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key):
                raise CompletionError("Set api_key_env to an environment variable name.")
            token = os.environ.get(key, "")
            if not token or not all(32 < ord(c) < 127 for c in token):
                raise CompletionError("Set the token in the variable named by api_key_env.")
            headers["Authorization"] = f"Bearer {token}"
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"

        with self._lock:
            cancelled = self._cancelled
        deadline = time.monotonic() + seconds
        try:
            for attempt in range(2):
                status, retry_after, data = self._exchange(endpoint, path, body, headers, seconds, deadline, cancelled)
                if 200 <= status < 300:
                    break
                if _quota_exhausted(status, data):
                    raise BackendUsageLimitError(f"HTTP {status}: check the account quota before resuming.")
                if status in (401, 403):
                    raise CompletionError(f"HTTP {status}: check api_key_env and model access.")
                if status in (404, 405):
                    if body is None:
                        raise _NoDiscovery("Model discovery unavailable.")
                    raise BackendConfigurationError(
                        f"HTTP {status} on {path}. Check the path in base_url and the model ID."
                    )
                # Only retry an explicit refusal with a short server-specified wait.
                # Never replay a timeout, redirect or ambiguous service failure.
                if status == 429 and attempt == 0 and retry_after in ("0", "1", "2"):
                    wait = int(retry_after)
                    if time.monotonic() + wait < deadline:
                        if cancelled.wait(wait):
                            raise CompletionError("Request cancelled.")
                        seconds = deadline - time.monotonic()
                        if seconds <= 0:
                            raise TimeoutError
                        continue
                if status == 429 or 500 <= status < 600:
                    raise CompletionError(f"HTTP {status}: service busy or rate limited. Check usage before retrying.")
                raise CompletionError(f"HTTP {status} on {path}: check the API root and model.")
            result = json.loads(data)
        except TimeoutError:
            raise CompletionError("Request timed out. Check service status and usage before retrying.") from None
        except (OSError, http.client.HTTPException):
            raise CompletionError("Connection failed. Check base_url, TLS and server availability.") from None
        except (ValueError, RecursionError):
            raise CompletionError(f"Invalid JSON on {path}. Check the API root.") from None
        if not isinstance(result, dict):
            raise CompletionError(f"Expected a JSON object on {path}.")
        return result

    def is_available(self) -> bool:
        self.discovery_note = ""
        self._reason = ""
        try:
            result = self._request("/models", timeout=5)
            if not isinstance(result.get("data"), list):
                raise CompletionError("Expected a model list in /models data.")
        except _NoDiscovery:
            self.discovery_note = (
                "Server reachable. Model list unavailable. The path in base_url may be wrong. "
                "Key and model access unverified."
            )
            return True
        except (CompletionError, BackendUsageLimitError) as exc:
            self._reason = str(exc)
            return False
        self.discovery_note = "Model list returned. Key and model access unverified."
        return True

    def unavailable_reason(self) -> str:
        return self._reason or "Check the API root, model and api_key_env."

    def _complete(
        self, messages: list[dict[str, str]], *, model: str | None = None, timeout: float | None = None
    ) -> str:
        result = self._request(
            "/chat/completions",
            {
                "model": model or self.model,
                "messages": messages,
                "stream": False,
            },
            timeout,
        )
        tokens = _token_count(result.get("usage"))
        if tokens is not None:
            with self._lock:
                self._tokens = (self._tokens or 0) + tokens
        choices = result.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise CompletionError("Missing completion choice. Check Chat Completions support.")
        choice = choices[0]
        if choice.get("finish_reason") == "length":
            raise CompletionError("Truncated completion. Reduce the body budget or increase the model window.")
        if choice.get("finish_reason") not in (None, "stop"):
            raise CompletionError("Incomplete completion. Check the model's finish reason.")
        message = choice.get("message")
        if not isinstance(message, dict) or message.get("role", "assistant") != "assistant":
            raise CompletionError("Expected an assistant message. Check the selected model.")
        text = message.get("content")
        if isinstance(text, str):
            text = text.strip()
            # Some templates include the opening tag in the assistant prefix.
            closing = re.search(r"(?m)^[ \t]*</think>[ \t]*\r?$", text)
            if closing:
                before = text[: closing.start()]
                if "<think>" not in before and not re.search(r"(?m)^## ", before):
                    text = text[closing.end() :].lstrip()
            while text.startswith("<think>"):
                _, _, text = text.partition("</think>")
                text = text.lstrip()
        if not isinstance(text, str) or not text:
            raise CompletionError("Missing assistant text. Check the model and output budget.")
        return text

    def synthesize_document_chunk(self, chunk: str, meta: dict[str, Any], prompt_template: str) -> str:
        return self.synthesize_source_page(chunk, meta, prompt_template, body_cap=self.usable_body_chars())

    def synthesize_source_page(
        self,
        raw_body: str,
        meta: dict[str, Any],
        prompt_template: str,
        *,
        body_cap: int = SESSION_BODY_SEND_CAP_CHARS,
        timeout: float | None = None,
    ) -> str:
        stable, tail = split_prompt_template(prompt_template)
        body = raw_body[:body_cap]
        if timeout is None and len(body) > SESSION_BODY_SEND_CAP_CHARS:
            if type(self.timeout) in (int, float) and 0 < self.timeout <= 86400:
                timeout = min(86400, page_timeout_seconds(self.timeout, len(body)))
        prompt = _render_prompt(tail, raw_body=body, meta=meta)
        messages = [{"role": "system", "content": stable}] if stable else []
        messages.append({"role": "user", "content": prompt})
        return self._complete(messages, timeout=timeout)

    def overview_completion(self, prompt: str, *, model: str | None = None) -> str:
        try:
            return self._complete([{"role": "user", "content": prompt}], model=model)
        except (BackendUsageLimitError, BackendConfigurationError) as exc:
            raise CompletionError(str(exc)) from None
