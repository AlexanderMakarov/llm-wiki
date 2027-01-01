"""Local Chat Completions protocol and CLI regression tests."""

import json
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from llmwiki import cli
from llmwiki.build import synthesize_overview
from llmwiki.candidates_harvest import run_harvest
from llmwiki.doctor.checks import check_synthesis_backend
from llmwiki.synth.base import PER_PAGE_MARKER, BackendUsageLimitError
from llmwiki.synth.openai_compatible import CompletionError
from llmwiki.synth.pipeline import resolve_backend
from llmwiki.topics_consolidate import load_cache, prepare_known_names
from tests.test_topics import _make_wiki


@pytest.fixture
def api():
    calls = []
    answer = {
        "choices": [
            {
                "message": {"role": "assistant", "content": "Final", "reasoning_content": "private"},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 22,
            "completion_tokens": 117,
            "completion_tokens_details": {"reasoning_tokens": 107},
        },
    }
    response = {"status": 200, "chat": answer, "models": {"data": [{"id": "example/model"}]}}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle_request(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            calls.append((self.path, self.headers.get("Authorization"), json.loads(body) if body else None))
            status = response["status"]
            if response.get("throttle") and len(calls) == 1:
                status = 429
            self.send_response(status)
            if "retry_after" in response:
                self.send_header("Retry-After", response["retry_after"])
            self.send_header("Location", "/unexpected")
            self.end_headers()
            data = response["chat" if body else "models"]
            if response.get("trickle"):
                for _ in range(40):
                    try:
                        self.wfile.write(b" ")
                    except OSError:
                        return
                    time.sleep(0.025)
            self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

        do_GET = do_POST = handle_request

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        settings = {
            "base_url": f"http://127.0.0.1:{server.server_port}/api/v1/",
            "model": "example/model",
            "usable_body_chars": 90000,
        }
        cfg = {"synthesis": {"backend": "openai_compatible", "openai_compatible": settings}}
        try:
            yield cfg, settings, calls, response
        finally:
            server.shutdown()
            worker.join()


def test_source_document_and_overview(api):
    cfg, _, calls, _ = api
    backend = resolve_backend(cfg)
    assert backend.is_available()
    assert calls == [("/api/v1/models", None, None)]
    template = "Stable\n" + PER_PAGE_MARKER + "\n{body}"
    data = "안녕하세요 Olá 日本語 🧭 " * 100
    assert backend.synthesize_source_page(data, {}, template) == "Final"
    assert calls[-1] == (
        "/api/v1/chat/completions",
        None,
        {
            "model": "example/model",
            "stream": False,
            "messages": [
                {"role": "system", "content": "Stable"},
                {"role": "user", "content": PER_PAGE_MARKER + "\n" + data},
            ],
        },
    )
    chunk = "A" * 85000
    assert backend.synthesize_document_chunk(chunk, {}, "{body}") == "Final"
    assert calls[-1][2]["messages"] == [{"role": "user", "content": chunk}]
    assert backend.overview_completion("Overview", model="small") == "Final"
    assert calls[-1][2]["model"] == "small"
    assert backend.take_usage() == (3 * 139, None)
    backend.reset_usage()
    assert backend.take_usage() == (None, None)


def test_bearer_cli_override_and_doctor(api, tmp_path, monkeypatch, capsys):
    cfg, settings, calls, response = api
    settings["api_key_env"] = "TEST_WIKI_KEY"
    sample = secrets.token_hex(16)
    monkeypatch.delenv("TEST_WIKI_KEY", raising=False)
    assert not resolve_backend(cfg).is_available()
    assert not calls
    monkeypatch.setenv("TEST_WIKI_KEY", sample)
    assert not check_synthesis_backend(cfg)
    backend = resolve_backend(cfg)
    backend.synthesize_source_page("Example", {}, "{body}", timeout=2)
    assert calls[-1][1] == f"Bearer {sample}"
    assert cli._estimate_model_for_backend(cfg) == ("example/model", True)
    cfg["synthesis"]["backend"] = "dummy"
    monkeypatch.setattr(cli, "_load_sessions_config", lambda: cfg)
    args = cli.build_parser().parse_args(
        ["synth", "--backend", "openai_compatible", "--check", "--vault", str(tmp_path)]
    )
    assert cli.cmd_synthesize(args) == 0
    assert "Key and model access unverified" in capsys.readouterr().out
    response.update(status=404)
    assert cli.cmd_synthesize(args) == 0
    assert "Model list unavailable" in capsys.readouterr().out
    assert calls[-1] == ("/api/v1/models", f"Bearer {sample}", None)
    assert cfg["synthesis"]["backend"] == "dummy"
    response.update(status=401, models={"error": sample})
    assert cli.cmd_synthesize(args) == 1
    out, err = capsys.readouterr()
    assert "401" in err and "api_key_env" in err and sample not in out + err


@pytest.mark.parametrize("status", [302, 400, 401, 402, 403, 429, 500, 503])
def test_failed_creation_is_not_replayed_or_echoed(api, status):
    cfg, _, calls, response = api
    response.update(status=status, chat={"error": "private data"})
    backend = resolve_backend(cfg)
    error = BackendUsageLimitError if status == 402 else CompletionError
    with pytest.raises(error, match=str(status)) as caught:
        backend.synthesize_source_page("secret body", {}, "{body}")
    assert "private" not in str(caught.value)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "reply",
    [
        b"broken",
        None,
        {},
        {"choices": []},
        {"choices": [{"message": {"content": " "}}]},
        {"choices": [{"message": {"reasoning_content": "private"}}]},
        {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]},
        {"choices": [{"finish_reason": "content_filter", "message": {"content": "partial"}}]},
    ],
)
def test_bad_completion_cannot_become_a_page(api, reply):
    cfg, _, calls, response = api
    response["chat"] = reply
    with pytest.raises(CompletionError):
        resolve_backend(cfg).overview_completion("text")
    assert len(calls) == 1


def test_overview_soft_failure(api):
    cfg, _, calls, response = api
    response["status"] = 503
    assert synthesize_overview({}, config=cfg) is None
    assert len(calls) == 1


def test_concurrent_usage(api):
    cfg, _, _, response = api
    response["chat"]["usage"] = {"total_tokens": 10}
    backend = resolve_backend(cfg)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(backend.overview_completion, ["page"] * 12)) == ["Final"] * 12
    assert backend.take_usage() == (120, None)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a URL",
        "http://example.com",
        "http://user@127.0.0.1",
        "https://example.com?a=b",
        "https://example.com:bad",
    ],
)
def test_invalid_endpoint(api, url):
    cfg, settings, calls, _ = api
    settings["base_url"] = url
    backend = resolve_backend(cfg)
    assert not backend.is_available()
    assert "base_url" in backend.unavailable_reason()
    assert not calls


def test_quota_stops_the_batch_without_echoing_the_body(api):
    cfg, _, calls, response = api
    response.update(status=429, chat={"error": {"code": "insufficient_quota", "message": "private"}})
    with pytest.raises(BackendUsageLimitError, match="quota") as info:
        resolve_backend(cfg).synthesize_source_page("text", {}, "{body}")
    assert "private" not in str(info.value)
    assert len(calls) == 1


def test_timeout_does_not_replay_generation(api, monkeypatch):
    cfg, _, _, _ = api
    attempts = []

    def timeout(connection, *args, **kwargs):
        attempts.append(connection.timeout)
        raise TimeoutError

    monkeypatch.setattr("http.client.HTTPConnection.request", timeout)
    with pytest.raises(CompletionError, match="timed out"):
        resolve_backend(cfg).synthesize_source_page("source", {}, "{body}", timeout=19)
    assert attempts == [19]


def test_unreachable_and_bad_configuration(api, monkeypatch):
    cfg, settings, calls, _ = api
    settings["timeout"] = -1
    backend = resolve_backend(cfg)
    assert not backend.is_available()
    assert "timeout" in backend.unavailable_reason()
    settings["timeout"] = 2

    def offline(connection):
        assert connection.timeout == 2
        raise ConnectionRefusedError

    monkeypatch.setattr("http.client.HTTPConnection.connect", offline)
    backend = resolve_backend(cfg)
    assert not backend.is_available()
    assert "Connection failed" in backend.unavailable_reason()
    assert not calls


def test_known_names_and_harvest(api, tmp_path):

    cfg, _, calls, response = api
    backend = resolve_backend(cfg)
    wiki = _make_wiki(tmp_path, {"first": ["Example"], "second": ["Example"], "third": ["Example"]})
    response["chat"]["choices"][0]["message"]["content"] = json.dumps(
        {
            "topics": [{"canonical": "Example", "kind": "entity", "description": "Sample.", "aliases": []}],
            "dropped": [],
        }
    )
    prepare_known_names(wiki, backend, cfg=cfg)
    assert len(calls) == 1
    assert "Example" in str(load_cache(wiki))
    assert run_harvest(wiki, backend=backend) == 0
    assert len(calls) == 1


def test_estimate_does_not_probe_or_assume_free(api, tmp_path, monkeypatch, capsys):
    cfg, _, calls, _ = api
    monkeypatch.setattr(cli, "_load_sessions_config", lambda: cfg)
    monkeypatch.setattr(cli, "resolve_state_file", lambda: tmp_path / "llmwiki-state.json")
    args = cli.build_parser().parse_args(["synth", "--estimate", "--vault", str(tmp_path)])
    assert cli.cmd_synthesize(args) == 0
    out = capsys.readouterr().out
    assert "incur charges" in out
    assert "Execution model: example/model" in out
    assert not calls


@pytest.mark.parametrize("status", [404, 405])
def test_discovery_optional(api, status):
    cfg, _, calls, response = api
    response.update(status=status, models=b"no listing")
    backend = resolve_backend(cfg)
    assert backend.is_available()
    response.update(status=200)
    assert backend.synthesize_source_page("text", {}, "{body}") == "Final"
    assert len(calls) == 2


@pytest.mark.parametrize(
    "status,detail",
    [(429, "You exceeded your current quota"), (403, "Key usage limit exceeded"), (400, "out of credits")],
)
def test_quota_wording_is_fatal_and_private(api, status, detail):
    cfg, _, calls, response = api
    response.update(status=status, chat={"message": detail + " private"}, retry_after="0")
    with pytest.raises(BackendUsageLimitError, match="quota") as exc:
        resolve_backend(cfg).synthesize_source_page("text", {}, "{body}")
    assert "private" not in str(exc.value)
    assert len(calls) == 1


def test_retry_only_a_short_explicit_throttle(api):
    cfg, _, calls, response = api
    response.update(throttle=True, retry_after="0")
    backend = resolve_backend(cfg)
    assert backend.overview_completion("test") == "Final"
    assert len(calls) == 2
    calls.clear()
    response.update(status=429)
    with pytest.raises(CompletionError, match="429"):
        backend.overview_completion("test")
    assert len(calls) == 2
    for wait in ["3", "invalid", "1"]:
        calls.clear()
        response.update(retry_after=wait)
        with pytest.raises(CompletionError, match="429"):
            backend.synthesize_source_page("test", {}, "{body}", timeout=0.5)
        assert len(calls) == 1


def test_deadline_even_with_progress(api):
    cfg, _, calls, response = api
    response.update(trickle=True)
    start = time.monotonic()
    with pytest.raises(CompletionError, match="timed out"):
        resolve_backend(cfg).synthesize_source_page("text", {}, "{body}", timeout=0.2)
    assert time.monotonic() - start < 0.9
    assert len(calls) == 1


def test_inline_reasoning_is_never_a_page(api):
    cfg, _, _, response = api
    backend = resolve_backend(cfg)
    message = response["chat"]["choices"][0]["message"]
    message["content"] = "  <think>private\nnotes</think>\n<think>again</think>\n## Summary"
    assert backend.overview_completion("test") == "## Summary"
    for content in ["<think>private", "<think>private</think> "]:
        message["content"] = content
        with pytest.raises(CompletionError, match="assistant"):
            backend.overview_completion("test")


@pytest.mark.parametrize("scheme,port", [("http", 80), ("https", 443)])
def test_ipv6_default_port(api, monkeypatch, scheme, port):
    cfg, settings, _, _ = api
    settings["base_url"] = f"{scheme}://[::1]/v1"
    addresses = []

    def observe(connection, *args):
        addresses.append((connection.host, connection.port))
        raise ConnectionRefusedError

    monkeypatch.setattr("http.client.HTTPConnection.request", observe)
    assert not resolve_backend(cfg).is_available()
    assert addresses == [("::1", port)]


def test_context_budget_and_page_deadline(api, monkeypatch):
    cfg, settings, _, _ = api
    del settings["usable_body_chars"]
    assert resolve_backend(cfg).usable_body_chars() == 2140
    settings["context_window_tokens"] = 200000
    backend = resolve_backend(cfg)
    timeouts = []

    def observe(connection, *args):
        timeouts.append(connection.timeout)
        raise ConnectionRefusedError

    monkeypatch.setattr("http.client.HTTPConnection.request", observe)
    with pytest.raises(CompletionError):
        backend.synthesize_document_chunk("x" * 16000, {}, "{body}")
    with pytest.raises(CompletionError):
        backend.synthesize_source_page("x" * 16000, {}, "{body}", body_cap=16000, timeout=3)
    assert timeouts == [360, 3]
