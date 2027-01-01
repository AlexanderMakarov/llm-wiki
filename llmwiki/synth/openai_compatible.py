"""Non-streaming text synthesis over the Chat Completions protocol."""

from __future__ import annotations

import http.client
import json
import os
import re
import threading
import urllib.parse
from typing import Any

from llmwiki.synth.base import (
    SESSION_BODY_SEND_CAP_CHARS,
    BackendUsageLimitError,
    BaseSynthesizer,
    load_body_budget_config,
    resolve_usable_body_chars,
    split_prompt_template,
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


class OpenAICompatibleSynthesizer(BaseSynthesizer):
    name = "openai_compatible"

    def __init__(self, cfg: dict[str, Any] | None):
        section = ((cfg or {}).get("synthesis") or {}).get(self.name)
        self._section = section if isinstance(section, dict) else {}
        model = self._section.get("model")
        self.model = model.strip() if isinstance(model, str) else ""
        self.timeout = self._section.get("timeout", 180)
        self._budget = load_body_budget_config(self._section, self.name)
        self._reason = ""
        self._lock = threading.Lock()
        self.reset_usage()

    def reset_usage(self) -> None:
        with self._lock:
            self._tokens: int | None = None

    def take_usage(self) -> tuple[int | None, None]:
        with self._lock:
            return self._tokens, None

    def usable_body_chars(self) -> int:
        return resolve_usable_body_chars(self._budget)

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

        # One connection per invocation. Never follow redirects with vault data
        # or replay a possibly billed generation after an ambiguous failure.
        connect = http.client.HTTPSConnection if endpoint.scheme == "https" else http.client.HTTPConnection
        conn = connect(endpoint.hostname, endpoint.port, timeout=seconds)
        try:
            conn.request("GET" if body is None else "POST", endpoint.path.rstrip("/") + path, body, headers)
            response = conn.getresponse()
            status = response.status
            if status in (401, 403):
                raise CompletionError(f"HTTP {status}: check api_key_env and model access.")
            if status == 402:
                raise BackendUsageLimitError("HTTP 402: check account credit before resuming.")
            if status == 429:
                try:
                    failure = json.loads(response.read(65536))
                except (ValueError, RecursionError):
                    failure = None
                error = failure.get("error") if isinstance(failure, dict) else None
                if isinstance(error, dict) and "insufficient_quota" in (error.get("code"), error.get("type")):
                    raise BackendUsageLimitError("HTTP 429: check the account quota before resuming.")
            if status == 429 or 500 <= status < 600:
                raise CompletionError(f"HTTP {status}: service busy or rate limited. Check usage before retrying.")
            if not 200 <= status < 300:
                raise CompletionError(f"HTTP {status} on {path}: check the API root and model.")
            result = json.loads(response.read())
        except TimeoutError:
            raise CompletionError("Request timed out. Check service status and usage before retrying.") from None
        except (OSError, http.client.HTTPException):
            raise CompletionError("Connection failed. Check base_url, TLS and server availability.") from None
        except (ValueError, RecursionError):
            raise CompletionError(f"Invalid JSON on {path}. Check the API root.") from None
        finally:
            conn.close()
        if not isinstance(result, dict):
            raise CompletionError(f"Expected a JSON object on {path}.")
        return result

    def is_available(self) -> bool:
        try:
            result = self._request("/models", timeout=5)
            if not isinstance(result.get("data"), list):
                raise CompletionError("Expected a model list in /models data.")
        except (CompletionError, BackendUsageLimitError) as exc:
            self._reason = str(exc)
            return False
        self._reason = ""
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
        if not isinstance(text, str) or not text.strip():
            raise CompletionError("Missing assistant text. Check the model and output budget.")
        return text.strip()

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
        prompt = _render_prompt(tail, raw_body=raw_body[:body_cap], meta=meta)
        messages = [{"role": "system", "content": stable}] if stable else []
        messages.append({"role": "user", "content": prompt})
        return self._complete(messages, timeout=timeout)

    def overview_completion(self, prompt: str, *, model: str | None = None) -> str:
        try:
            return self._complete([{"role": "user", "content": prompt}], model=model)
        except BackendUsageLimitError as exc:
            raise CompletionError(str(exc)) from None
