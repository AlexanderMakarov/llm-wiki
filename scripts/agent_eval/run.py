#!/usr/bin/env python3
"""Measure when an agent uses a skill or its MCP tools, old wording against new.

Runs the prompts of a case file through headless Claude Code twice: with the
``llmwiki`` package from ``--baseline`` and with the one in the working tree.
Each side gets its own skill and its own MCP server, both bound to a temporary
vault. The real vault is never read. See ``README.md`` next to this file.

    python3 scripts/agent_eval/run.py --rehearse --runs 1    # free
    python3 scripts/agent_eval/run.py --save NAME            # spends AI tokens

Exit code 0 means every planned run gave a valid result. Failed runs or a run
stopped by ``--max-usd`` exit 1. The scores themselves never change the code.
"""

from __future__ import annotations

import argparse
import getpass
import io
import json
import os
import posixpath
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections import deque
from collections.abc import Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from stand_in_model import PROJECT, Call, StandInModel

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
PROMPTS_FILE = HERE / "prompts" / "recall.json"
RESULTS_DIR = HERE / "results"

# File tools and the inputs that hold a path. Grep's pattern is text, not a path.
FILE_TOOLS = {"Read": ("file_path",), "Grep": ("path",), "Glob": ("path", "pattern")}
# Loads deferred tool definitions. It is a step towards any tool, so it says
# nothing about whether the agent will look in the wiki.
NEUTRAL_TOOLS = {"ToolSearch"}
# Agents often read the code first and look in the wiki after four or five calls.
OTHER_TOOL_LIMIT = 8
SEARCH_LIMIT = 3

RUN_TIMEOUT_S = 240.0
RUN_CAP_USD = 0.2

VERSIONS = ("old", "new")
CUES = ("past", "none", "named")


@dataclass(frozen=True)
class Rates:
    """USD per million tokens. Cache writes are derived from the input price."""

    input: float
    output: float
    cache_read: float


# https://platform.claude.com/docs/en/about-claude/pricing
# The cache-read discount differs between models, so it is listed, not derived.
PRICES = {
    "claude-sonnet-5-6": Rates(2.0, 10.0, 0.10),
    "claude-sonnet-5-5": Rates(2.0, 10.0, 0.10),
    "claude-sonnet-5": Rates(2.0, 10.0, 0.20),
    "claude-sonnet-4-6": Rates(3.0, 15.0, 0.30),
    "claude-opus-5-6": Rates(4.0, 20.0, 0.20),
    "claude-opus-5-5": Rates(4.0, 20.0, 0.20),
    "claude-opus-5": Rates(5.0, 25.0, 0.50),
    "claude-haiku-4-5": Rates(1.0, 5.0, 0.10),
    "claude-fable-5": Rates(10.0, 50.0, 1.0),
}
CACHE_WRITE_5M = 1.25
CACHE_WRITE_1H = 2.0


def rates_for(model: str) -> tuple[Rates, bool]:
    """Return the rates for ``model`` and whether the model is in the table.

    An unknown model gets the highest rate of each kind, so spend is never
    understated.
    """
    name = re.sub(r"\[.*\]$", "", model)
    name = re.sub(r"-\d{8}$", "", name)
    if name in PRICES:
        return PRICES[name], True
    table = PRICES.values()
    return Rates(
        max(r.input for r in table),
        max(r.output for r in table),
        max(r.cache_read for r in table),
    ), False


def usage_cost(model: str, usage: dict[str, Any]) -> float:
    """Return the USD price of one API message's token usage."""
    rates, _ = rates_for(model)
    written = usage.get("cache_creation_input_tokens") or 0
    detail = usage.get("cache_creation") or {}
    short = detail.get("ephemeral_5m_input_tokens") or 0
    # Tokens the breakdown leaves out are priced as the dearer 1-hour write.
    long = max(written - short, detail.get("ephemeral_1h_input_tokens") or 0)
    return (
        (usage.get("input_tokens") or 0) * rates.input
        + short * rates.input * CACHE_WRITE_5M
        + long * rates.input * CACHE_WRITE_1H
        + (usage.get("cache_read_input_tokens") or 0) * rates.cache_read
        + (usage.get("output_tokens") or 0) * rates.output
    ) / 1e6


@dataclass(frozen=True)
class Case:
    """What a case file describes: the skill and tools under test, and the prompts."""

    skill: str
    server: str
    search_tool: str
    page_tool: str
    project_files: dict[str, str]
    vault: str
    prompts: list[dict[str, Any]]

    @classmethod
    def load(cls, path: Path) -> Case:
        """Read a case file."""
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    @property
    def search(self) -> str:
        """The search tool's name as the agent sees it."""
        return f"mcp__{self.server}__{self.search_tool}"

    @property
    def page(self) -> str:
        """The page tool's name as the agent sees it."""
        return f"mcp__{self.server}__{self.page_tool}"


@dataclass
class Search:
    """One search call. ``hit`` is None until its result arrives."""

    input: dict[str, Any]
    hit: bool | None = None

    @property
    def words(self) -> str:
        """The text the agent searched for."""
        text = self.input.get("term") or self.input.get("question")
        return str(text) if text else json.dumps(self.input, ensure_ascii=False)

    @property
    def blank(self) -> bool:
        """Whether the call names nothing to search for.

        Claude Code lets an agent call a deferred tool before its parameters are
        loaded. The server rejects such a call, and the agent tries again.
        """
        return not (self.input.get("term") or self.input.get("question")
                    or self.input.get("list_sources") or self.input.get("mode") == "filter")


@dataclass
class RunResult:
    """Outcome of one agent run. ``error`` set means the run counts for nothing."""

    first: str | None = None
    found: bool = False
    searches: list[Search] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    error: str | None = None
    cost: float = 0.0
    models: set[str] = field(default_factory=set)
    skills: list[str] = field(default_factory=list)
    ended: str | None = None

    @property
    def looked(self) -> bool:
        """Whether the agent looked in the wiki at all."""
        return self.first is not None

    @property
    def found_first(self) -> bool:
        """Whether the first search for something already returned an expected page."""
        return next((bool(s.hit) for s in self.searches if not s.blank), False)

    @property
    def blank_searches(self) -> int:
        """How many search calls named nothing to search for."""
        return sum(s.blank for s in self.searches)


@dataclass(frozen=True)
class Side:
    """One wording under test: a project with its skill, a vault, an MCP config."""

    case: Case
    project: Path
    vault: Path
    mcp_config: Path


class StreamJudge:
    """Reads one run's stream-json events and decides its outcome.

    ``pages`` are the vault pages that answer the prompt. Without any, the run
    is decided by the first lookup. With some, it goes on until one is found or
    the agent has had enough attempts.
    """

    def __init__(self, side: Side, pages: Iterable[str] = ()) -> None:
        self.decided = False
        self._side = side
        self._case = side.case
        self._pages = set(pages)
        self._run = RunResult()
        self._ready = False
        self._finished = False
        self._others = 0
        self._message_id: str | None = None
        self._pending: dict[str, tuple[str, Any]] = {}
        self._usage: dict[str, tuple[str, dict[str, Any]]] = {}
        self._reported_cost: float | None = None

    def feed(self, event: dict[str, Any]) -> bool:
        """Take one event. Return True when the run can be stopped."""
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            self._check_init(event)
        elif kind == "assistant":
            self._assistant(event.get("message") or {})
        elif kind == "user":
            self._tool_results(event.get("message") or {})
        elif kind == "result":
            self._result(event)
        return self.decided

    def _fail(self, reason: str) -> None:
        self._run.error = reason
        self._stop("error")

    def _stop(self, why: str) -> None:
        self._run.ended = why
        self.decided = True

    def _check_init(self, event: dict[str, Any]) -> None:
        status = {s.get("name"): s.get("status") for s in event.get("mcp_servers") or []}
        server, skill = self._case.server, self._case.skill
        self._run.skills = [str(s) for s in event.get("skills") or []]
        foreign = sorted(str(name) for name in status if name != server)
        foreign += [str(p.get("name")) for p in event.get("plugins") or []
                    if not str(p.get("source") or "").endswith("@builtin")]
        if foreign:
            self._fail(f"not isolated, also loaded: {', '.join(foreign)}")
        elif status.get(server) != "connected":
            self._fail(f"MCP server not connected (status: {status.get(server, 'missing')})")
        elif skill not in self._run.skills:
            self._fail(f"skill {skill} not loaded")
        else:
            self._ready = True

    def _assistant(self, message: dict[str, Any]) -> None:
        message_id = message.get("id")
        # One message can arrive as several events with the same id and usage.
        self._usage[str(message_id)] = (message.get("model") or "", message.get("usage") or {})
        # A message's calls run in parallel, so the limit applies only once the
        # whole message is known to hold no lookup.
        if message_id != self._message_id and self._others >= OTHER_TOOL_LIMIT:
            self._stop(f"stopped after {self._others} other tool calls")
            return
        self._message_id = message_id
        for block in message.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                self._tool_call(block)
            if self.decided:
                return

    def _tool_call(self, block: dict[str, Any]) -> None:
        name, call_id = block.get("name"), str(block.get("id"))
        given = block.get("input") or {}
        if name == "Skill" and given.get("skill") == self._case.skill:
            self._looked("skill")
        elif name == self._case.search:
            search = Search(given)
            self._run.searches.append(search)
            self._pending[call_id] = ("search", search)
            self._looked("tool")
        elif name == self._case.page:
            path = posixpath.normpath(str(given.get("path") or ""))
            self._pending[call_id] = ("page", path.removeprefix(f"{self._side.vault}/"))
            self._looked("tool")
        elif name in FILE_TOOLS:
            self._file_call(name, call_id, given)
        elif name not in NEUTRAL_TOOLS:
            self._others += 1

    def _file_call(self, name: str, call_id: str, given: dict[str, Any]) -> None:
        targets = [
            Path(os.path.normpath(self._side.project / Path(str(given[key])).expanduser()))
            for key in FILE_TOOLS[name] if given.get(key)
        ]
        vault, home = self._side.vault, Path.home()
        in_vault = [t for t in targets if t.is_relative_to(vault)]
        if in_vault:
            self._pending[call_id] = (
                ("page", in_vault[0].relative_to(vault).as_posix()) if name == "Read" else ("listing", None))
            self._looked("file")
            return
        self._others += 1
        if any(t.is_relative_to(home) or home.is_relative_to(t) for t in targets):
            self._pending[call_id] = ("home", None)

    def _looked(self, how: str) -> None:
        if self._run.first is None:
            self._run.first = how
            self._others = 0
        if not self._pages:
            self._stop("looked")

    def _tool_results(self, message: dict[str, Any]) -> None:
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            kind, detail = self._pending.pop(str(block.get("tool_use_id")), (None, None))
            failed = bool(block.get("is_error"))
            if kind == "search":
                text = _result_text(block)
                detail.hit = not failed and not self._pages.isdisjoint(listed_pages(text))
                self._run.found |= detail.hit
            elif kind == "page" and not failed:
                self._run.opened.append(detail)
                self._run.found |= detail in self._pages
            elif kind == "home" and not failed:
                self._fail("not isolated: the agent read files in the home directory")
                return
        returned = sum(s.hit is not None and not s.blank for s in self._run.searches)
        if self._run.found:
            self._stop("found")
        elif returned >= SEARCH_LIMIT and not self._pending:
            self._stop(f"stopped after {returned} searches")

    def _result(self, event: dict[str, Any]) -> None:
        cost = event.get("total_cost_usd")
        if isinstance(cost, int | float):
            self._reported_cost = float(cost)
        if event.get("is_error") or event.get("subtype") != "success":
            detail = str(event.get("result") or "").strip()[:200]
            self._run.error = f"agent error ({event.get('subtype')}) {detail}".strip()
        self._finished = True
        self._run.ended = "answered"

    def result(self, failure: str | None = None) -> RunResult:
        """Return the outcome. ``failure`` describes how the process ended badly."""
        run = self._run
        if run.error is None and not self.decided:
            run.error = failure or (None if self._finished else "ended without a result")
        if run.error is None and not self._ready:
            run.error = "no init event"
        if self._reported_cost is not None:
            run.cost = self._reported_cost
        else:
            run.cost = sum(usage_cost(model, usage) for model, usage in self._usage.values())
        run.models = {model for model, usage in self._usage.values() if usage_cost(model, usage) > 0}
        return run


# How the search tool names a page: a line of its own in match mode, a heading
# in extract mode, a field in JSON.
_LISTED = re.compile(
    r"""^(?:\#\#\ `                 # extract
         |\s*"path":\ "            # json
         |                         # match
        )(wiki/[^`"\n]+?\.md)(?:[`"]|\s|$)""", re.MULTILINE | re.VERBOSE)
# Filter mode: an indented row, after a score or date, with the path inside wiki/.
_FILTERED = re.compile(r"^  (?:[-\d.]*  )?([^:\s][^\n]*?\.md)  — ", re.MULTILINE)


def listed_pages(text: str) -> set[str]:
    """Return the pages a search result lists.

    ``text`` is what the model received. Claude Code cuts a large result to a
    short preview, or replaces it with an error, so a page beyond the cut is not
    listed. Neither is a path quoted from the body of another page.
    """
    return set(_LISTED.findall(text)) | {f"wiki/{path}" for path in _FILTERED.findall(text)}


def _result_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, list):
        return "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    return str(content or "")


def agent_env(stand_in: str | None = None) -> dict[str, str]:
    """Return the environment of the agent process.

    With ``stand_in``, the URL of the local model, no paid call is possible: the
    login and provider settings are dropped, the key is a dummy, and every other
    address goes to a proxy that does not exist.
    """
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    if stand_in is not None:
        dropped = ("ANTHROPIC_", "CLAUDE_CODE_", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
        env = {k: v for k, v in env.items() if not k.upper().startswith(dropped)}
        env |= {
            "ANTHROPIC_BASE_URL": stand_in,
            "ANTHROPIC_API_KEY": "stand-in-no-real-key",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "HTTP_PROXY": "http://127.0.0.1:9",
            "HTTPS_PROXY": "http://127.0.0.1:9",
            "NO_PROXY": "127.0.0.1",
        }
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


class AgentRunner:
    """Starts ``claude`` processes and can stop all of them."""

    def __init__(self, claude: str, model: str, timeout: float, env: dict[str, str] | None = None) -> None:
        self._claude = claude
        self._model = model
        self._timeout = timeout
        self._env = agent_env() if env is None else env
        self._live: set[subprocess.Popen[str]] = set()
        self._lock = threading.Lock()
        self._stopped = False

    def command(self, prompt: str, side: Side) -> list[str]:
        """Return the headless command line for one prompt.

        File tools work in the project without a rule. Beyond it they may read
        only the temporary vault, and the home directory is denied outright,
        because the skill under test can send the agent looking for vault files.
        """
        return [
            self._claude, "-p", prompt,
            "--model", self._model,
            "--setting-sources", "project",
            "--strict-mcp-config", "--mcp-config", str(side.mcp_config),
            "--no-session-persistence",
            "--output-format", "stream-json", "--verbose",
            "--max-budget-usd", str(RUN_CAP_USD),
            "--disallowedTools", "Bash,Edit,Write,WebSearch,WebFetch,Agent,Read(~/**)",
            "--allowedTools",
            ",".join(["Skill", "ToolSearch", side.case.search, side.case.page, f"Read(/{side.vault}/**)"]),
        ]

    def run(self, prompt: str, side: Side, pages: Iterable[str] = ()) -> RunResult:
        """Run one prompt against one side and judge it."""
        judge = StreamJudge(side, pages)
        timed_out = threading.Event()
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as stderr:
            try:
                with self._lock:
                    if self._stopped:
                        return RunResult(error="stopped")
                    proc = subprocess.Popen(
                        self.command(prompt, side),
                        cwd=side.project, env=self._env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=stderr,
                        encoding="utf-8", errors="replace", start_new_session=True,
                    )
                    self._live.add(proc)
            except OSError as exc:
                return RunResult(error=f"could not start claude: {exc}")

            def expire() -> None:
                timed_out.set()
                _kill_group(proc)

            timer = threading.Timer(self._timeout, expire)
            timer.daemon = True
            timer.start()
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(event, dict) and judge.feed(event):
                        break
                else:
                    proc.wait()
            finally:
                timer.cancel()
                # The group also holds the MCP server, which must not linger.
                _kill_group(proc)
                proc.wait()
                proc.stdout.close()
                with self._lock:
                    self._live.discard(proc)
            failure = None
            if timed_out.is_set():
                failure = f"timed out after {self._timeout:g}s"
            elif proc.returncode != 0:
                stderr.seek(0)
                failure = f"exit code {proc.returncode} {stderr.read().strip()[-200:]}".strip()
        return judge.result(failure)

    def stop_all(self) -> None:
        """Kill every live run and refuse new ones."""
        with self._lock:
            self._stopped = True
            for proc in self._live:
                _kill_group(proc)


def _kill_group(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


LAUNCHER = """\
import sys
from pathlib import Path

import llmwiki
from llmwiki.mcp import server

package_root, vault = map(Path, sys.argv[1:])
if Path(llmwiki.__file__).resolve().parent.parent != package_root.resolve():
    sys.exit("wrong llmwiki package: " + llmwiki.__file__)
server.REPO_ROOT = vault
sys.exit(server.main())
"""


def extract_baseline(ref: str, dest: Path) -> None:
    """Write the ``llmwiki`` package as of ``ref`` under ``dest``."""
    archive = subprocess.run(
        ["git", "-C", str(REPO), "archive", ref, "llmwiki"], capture_output=True, check=False)
    if archive.returncode != 0:
        raise SystemExit(f"error: cannot read baseline {ref}: {archive.stderr.decode().strip()}")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(dest, filter="data")


def vault_files(case: Case) -> list[str]:
    """Return the tracked pages and raw files of the case's vault, relative to it.

    Untracked files are left out: they are local output and differ per machine.
    """
    listed = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--", f"{case.vault}/wiki", f"{case.vault}/raw"],
        capture_output=True, text=True, check=False).stdout.split("\0")
    return [name.removeprefix(f"{case.vault}/") for name in listed if name and (REPO / name).is_file()]


def expected_pages(case: Case, files: Iterable[str]) -> dict[str, set[str]]:
    """Return the vault pages that answer each recall prompt.

    A ``*`` stays within one path segment. A pattern without a match stops the
    test, because its prompt could never succeed.
    """
    paths = [PurePosixPath(f) for f in files]
    found: dict[str, set[str]] = {}
    unmatched = []
    for prompt in case.prompts:
        if not prompt["recall"]:
            continue
        found[prompt["id"]] = set()
        for pattern in prompt["pages"]:
            depth = len(PurePosixPath(pattern).parts)
            matches = {str(p) for p in paths if len(p.parts) == depth and p.match(pattern)}
            found[prompt["id"]] |= matches
            if not matches:
                unmatched.append(f"{pattern} (prompt {prompt['id']})")
    if unmatched:
        raise SystemExit(f"error: no page in {case.vault}/ matches {', '.join(unmatched)}")
    return found


def _write_files(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def build_side(root: Path, case: Case, baseline: str | None) -> Side:
    """Create the project, vault, and server for one wording under ``root``.

    The working tree's package is copied, so edits made during the test do not
    reach it and the checkout's ``config.json`` is out of its sight.
    """
    package_root = root / "package"
    package_root.mkdir(parents=True)
    if baseline is None:
        shutil.copytree(REPO / "llmwiki", package_root / "llmwiki",
                        ignore=shutil.ignore_patterns("__pycache__"))
    else:
        extract_baseline(baseline, package_root)
    project, vault = root / "project", root / "vault"
    _write_files(project, case.project_files)
    for name in vault_files(case):
        (vault / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / case.vault / name, vault / name)
    skill = package_root / "llmwiki" / "agent_kit" / "skills" / case.skill
    if not (skill / "SKILL.md").is_file():
        raise SystemExit(f"error: no {case.skill} skill in {baseline or 'the working tree'}")
    shutil.copytree(skill, project / ".claude" / "skills" / case.skill)
    launcher = root / "serve.py"
    launcher.write_text(LAUNCHER, encoding="utf-8")
    config = root / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {case.server: {
        "command": sys.executable,
        "args": [str(launcher), str(package_root), str(vault)],
        "env": {
            "PYTHONPATH": str(package_root),
            "PYTHONDONTWRITEBYTECODE": "1",
            "LLMWIKI_MCP_TELEMETRY": "0",
        },
    }}}), encoding="utf-8")
    return Side(case, project, vault, config)


def descriptions(side: Side) -> dict[str, str]:
    """Return the texts under comparison: the skill's and both tools' descriptions.

    The tools' texts come from the side's own server, so a server that does not
    start is found before any run is paid for.
    """
    case = side.case
    skill = (side.project / ".claude" / "skills" / case.skill / "SKILL.md").read_text(encoding="utf-8")
    header = skill.split("\n---", 1)[0]
    match = re.search(r"^description:[ \t]*(?:[>|][+-]?[ \t]*\n)?(.*(?:\n[ \t]+.*)*)", header, re.MULTILINE)
    texts = {f"skill {case.skill}": " ".join(match.group(1).split()).strip("\"'") if match else ""}
    server = json.loads(side.mcp_config.read_text(encoding="utf-8"))["mcpServers"][case.server]
    done = subprocess.run(
        [server["command"], *server["args"]], env={**os.environ, **server["env"]}, cwd=side.project,
        input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n",
        capture_output=True, text=True, timeout=60, check=False)
    try:
        listed = {t["name"]: t["description"] for t in json.loads(done.stdout.splitlines()[0])["result"]["tools"]}
        return texts | {f"tool {name}": listed[name] for name in (case.search_tool, case.page_tool)}
    except (IndexError, KeyError, json.JSONDecodeError):
        raise SystemExit(f"error: the MCP server did not list its tools: {done.stderr.strip()[-300:]}") from None


@dataclass
class Cell:
    """All runs of one prompt with one wording."""

    recall: bool
    cue: str | None = None
    results: list[RunResult] = field(default_factory=list)

    @property
    def valid(self) -> list[RunResult]:
        """Runs that gave an answer."""
        return [r for r in self.results if r.error is None]


Cells = dict[tuple[str, str], Cell]


def run_all(
    runner: AgentRunner, sides: dict[str, Side], prompts: list[dict[str, Any]],
    expected: dict[str, set[str]], runs: int, workers: int, max_usd: float,
) -> tuple[Cells, bool]:
    """Run every prompt with every wording. Return the cells and whether all ran.

    The first repeat of a pair fills the prompt cache for its other repeats, so
    those wait for it. A run starts only if the budget covers it and every run
    in flight at the per-run cap.
    """
    cells: Cells = {(v, p["id"]): Cell(p["recall"], p.get("cue")) for p in prompts for v in VERSIONS}
    by_id = {p["id"]: p for p in prompts}
    queue = deque(cells)
    total = len(cells) * runs
    spent, done = 0.0, 0
    active: dict[Future[RunResult], tuple[str, str]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            while queue or active:
                while (queue and len(active) < workers
                       and spent + RUN_CAP_USD * (len(active) + 1) <= max_usd):
                    key = queue.popleft()
                    asked = by_id[key[1]]
                    active[pool.submit(
                        runner.run, asked["prompt"], sides[key[0]], expected.get(key[1], ()))] = key
                if not active:
                    return cells, False
                finished, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in finished:
                    key = active.pop(future)
                    result = future.result()
                    cell = cells[key]
                    if not cell.results:
                        queue.extendleft([key] * (runs - 1))
                    cell.results.append(result)
                    spent += result.cost
                    done += 1
                    outcome = (f"ERROR {result.error}" if result.error
                               else "did not look" if not result.looked
                               else f"looked ({result.first} first)" if not cell.recall
                               else f"looked ({result.first} first), {'found' if result.found else 'not found'}")
                    print(f"[{done}/{total}] ${spent:.2f} {key[0]} {key[1]}: {outcome}", flush=True)
        except BaseException:
            runner.stop_all()
            raise
    return cells, True


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}% ({part}/{whole})" if whole else "n/a"


def table_rows(cells: Cells) -> list[tuple[str, ...]]:
    """Return the old-against-new table, in percentages of runs, header first."""
    groups: list[tuple[str, bool, str | None]] = [("recall, all", True, None)]
    groups += [(f"recall, cue: {cue}", True, cue) for cue in CUES]
    groups.append(("near-miss", False, None))
    rows = [("group", *(f"{v} {what}" for what in ("looked", "found", "found 1st search") for v in VERSIONS))]
    for label, recall, cue in groups:
        looked, found, first = [], [], []
        for version in VERSIONS:
            valid = [r for (v, _), c in cells.items() for r in c.valid
                     if v == version and c.recall == recall and cue in (None, c.cue)]
            lookups = [r for r in valid if r.looked]
            looked.append(_percent(len(lookups), len(valid)))
            found.append(_percent(sum(r.found for r in lookups), len(lookups)) if recall else "-")
            first.append(_percent(sum(r.found_first for r in lookups), len(lookups)) if recall else "-")
        rows.append((label, *looked, *found, *first))
    return rows


def format_table(cells: Cells) -> str:
    """Return the old-against-new table as plain text."""
    rows = table_rows(cells)
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip() for row in rows)


def format_prompts(cells: Cells) -> str:
    """Return the looked rate and search words of every prompt.

    Runs are separated by ``|``. A ``*`` marks a search that returned an
    expected page.
    """
    lines = ["Search words per prompt (runs split by |, * = returned an expected page):"]
    for ident in dict.fromkeys(i for _, i in cells):
        cell = cells[VERSIONS[0], ident]
        lines.append(f"\n{ident} ({f'recall, cue: {cell.cue}' if cell.recall else 'near-miss'})")
        for version in VERSIONS:
            valid = cells[version, ident].valid
            lookups = [r for r in valid if r.looked]
            text = f"  {version}: looked {_percent(len(lookups), len(valid))}"
            if cell.recall and lookups:
                text += f", found {_percent(sum(r.found for r in lookups), len(lookups))}"
            if any(r.searches for r in lookups):
                text += ": " + " | ".join(
                    ", ".join("(blank call)" if s.blank else f'"{s.words}"' + ("*" if s.hit else "")
                              for s in r.searches) or "no search"
                    for r in lookups)
            lines.append(text)
    return "\n".join(lines)


def _results_of(cells: Cells, version: str) -> list[RunResult]:
    return [r for (v, _), c in cells.items() if v == version for r in c.results]


def format_totals(cells: Cells, runs: int, complete: bool, max_usd: float) -> list[str]:
    """Return the lines about errors, spend, and completeness."""
    lines = ["found: share of the runs that looked. Near-misses stop at the first lookup."]
    for version in VERSIONS:
        results = _results_of(cells, version)
        first = [r.first for r in results if r.looked and r.error is None]
        came = ", ".join(f"{how} {_percent(first.count(how), len(first))}" for how in ("skill", "tool", "file"))
        lines.append(
            f"{version}: came first: {came}; "
            f"blank search calls in {sum(r.blank_searches > 0 for r in results)} runs; "
            f"cut off before looking {sum(not r.looked and (r.ended or '').startswith('stopped') for r in results)}; "
            f"errors {sum(r.error is not None for r in results)}; "
            f"spend ${sum(r.cost for r in results):.2f}")
    everything = [r for c in cells.values() for r in c.results]
    lines.append(f"total: {len(everything)} of {len(cells) * runs} runs, "
                 f"spend ${sum(r.cost for r in everything):.2f}")
    unscored = [f"{v} {i}" for (v, i), c in cells.items() if c.results and not c.valid]
    if unscored:
        lines.append(f"No valid run, left out of the percentages: {', '.join(unscored)}")
    unknown = sorted(set().union(*(r.models for r in everything)))
    unknown = [m for m in unknown if not rates_for(m)[1]]
    if unknown:
        lines.append(f"No price known for {', '.join(unknown)}: used the highest rates in the table.")
    if not complete:
        lines.append(f"PARTIAL RESULT: stopped by --max-usd {max_usd:g}. Do not compare these scores.")
    return lines


def format_summary(cells: Cells, runs: int, complete: bool, max_usd: float) -> str:
    """Return the full report printed at the end."""
    return "\n".join([format_prompts(cells), "", format_table(cells), "",
                      *format_totals(cells, runs, complete, max_usd)])


@contextmanager
def client_leftovers(tmp: Path) -> Iterator[None]:
    """Remove what Claude Code stored for projects under ``tmp``, once they are done.

    It saves large tool results under its own folder, named after the project
    path. ``tmp`` is unique to this test, so nothing else can match.
    """
    try:
        yield
    finally:
        root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
        for folder in root.glob(re.sub(r"[^A-Za-z0-9]", "-", str(tmp.resolve())) + "-*"):
            shutil.rmtree(folder, ignore_errors=True)


def _git(*args: str) -> str:
    done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=False)
    return done.stdout.strip()


def describe_setup(args: argparse.Namespace, claude: str, sides: dict[str, Side]) -> dict[str, Any]:
    """Return what was compared and with which versions. Taken before the runs."""
    version = subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=60, check=False)
    return {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "case": args.prompts.stem,
        "model": args.model,
        "claude_version": version.stdout.strip() or "unknown",
        "baseline": args.baseline,
        "baseline_commit": _git("rev-parse", f"{args.baseline}^{{commit}}"),
        "vault": sides["new"].case.vault,
        "vault_commit": _git("log", "-1", "--format=%H", "--", sides["new"].case.vault),
        "new_commit": _git("rev-parse", "HEAD"),
        "new_has_uncommitted_changes": bool(_git("status", "--porcelain")),
        "runs_per_prompt": args.runs,
        "descriptions": {version: descriptions(side) for version, side in sides.items()},
    }


# Account names that are ordinary words and identify nobody.
COMMON_NAMES = {"admin", "build", "home", "localhost", "root", "runner", "test", "ubuntu", "user", "users"}


def scrub(text: str) -> str:
    """Remove what identifies this machine: paths, account and host names, ids."""
    for folder, name in ((REPO, "[repo]"), (Path.home(), "[home]")):
        text = text.replace(str(folder), name)
    text = re.sub(r"(?<![\w.\]])/(?:home|Users|root|tmp|var|private)/[^\s\"'`,;)]*", "[path]", text)
    text = re.sub(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", "[id]", text, flags=re.IGNORECASE)
    host = socket.gethostname()
    for name, label in ((getpass.getuser(), "[user]"), (Path.home().name, "[user]"),
                        (host, "[host]"), (host.split(".")[0], "[host]")):
        if len(name) > 2 and name.lower() not in COMMON_NAMES:
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", label, text, flags=re.IGNORECASE)
    return text


def _scrub_all(value: Any) -> Any:
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, dict):
        return {k: _scrub_all(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_all(v) for v in value]
    return value


def to_json(setup: dict[str, Any], prompts: list[dict[str, Any]], cells: Cells, complete: bool) -> dict[str, Any]:
    """Return the per-prompt results, free of machine details."""
    def run(result: RunResult) -> dict[str, Any]:
        return {
            "error": result.error, "looked": result.looked, "first": result.first,
            "found": result.found, "found_first_search": result.found_first,
            "searches": [{**s.input, "hit": s.hit} for s in result.searches],
            "blank_searches": result.blank_searches, "ended": result.ended,
            "opened": result.opened, "cost_usd": round(result.cost, 6),
        }

    def side(cell: Cell) -> dict[str, Any]:
        valid = cell.valid
        lookups = [r for r in valid if r.looked]
        return {
            "valid_runs": len(valid),
            "looked": len(lookups),
            "found": sum(r.found for r in lookups) if cell.recall else None,
            "found_first_search": sum(r.found_first for r in lookups) if cell.recall else None,
            "runs": [run(r) for r in cell.results],
        }

    everything = [r for c in cells.values() for r in c.results]
    return _scrub_all({
        **setup,
        "model_ids": sorted(set().union(*(r.models for r in everything))),
        "partial": not complete,
        "errors": sum(r.error is not None for r in everything),
        "cost_usd": round(sum(r.cost for r in everything), 6),
        "prompts": [{**p, **{v: side(cells[v, p["id"]]) for v in VERSIONS}} for p in prompts],
    })


def to_markdown(setup: dict[str, Any], cells: Cells, complete: bool, max_usd: float) -> str:
    """Return the readable report, free of machine details."""
    everything = [r for c in cells.values() for r in c.results]
    rows = table_rows(cells)
    errors = [f"- {version} {ident}: {r.error}" for (version, ident), c in cells.items()
              for r in c.results if r.error]
    dirty = " with uncommitted changes" if setup["new_has_uncommitted_changes"] else ""
    ids = ", ".join(sorted(set().union(*(r.models for r in everything)))) or "no answer"
    parts = [
        f"# {setup['case']}, {setup['date']}{'' if complete else ' (PARTIAL)'}",
        "\n".join([
            f"- Model: {setup['model']} ({ids})",
            f"- Claude Code: {setup['claude_version']}",
            f"- Old: `{setup['baseline']}` at `{setup['baseline_commit'][:12]}`",
            f"- New: working tree at `{setup['new_commit'][:12]}`{dirty}",
            f"- Vault: `{setup['vault']}/` as of `{setup['vault_commit'][:12]}`",
            f"- Runs per prompt: {setup['runs_per_prompt']}",
        ]),
        "## Summary",
        "\n".join("| " + " | ".join(row) + " |" for row in [rows[0], ("---",) * len(rows[0]), *rows[1:]]),
        "\n".join(f"- {line}" for line in format_totals(cells, setup["runs_per_prompt"], complete, max_usd)),
        "## Prompts",
        f"```text\n{format_prompts(cells)}\n```",
        "## Errors",
        "\n".join(errors) or "None.",
        "## Texts compared",
    ]
    for name in setup["descriptions"]["old"]:
        parts.append(f"### {name}")
        parts += [f"{version.capitalize()}:\n\n````text\n{setup['descriptions'][version][name]}\n````"
                  for version in VERSIONS]
    return scrub("\n\n".join(parts)) + "\n"


def _home_file() -> Path:
    """Return a real file in the home directory for the denied read, if there is one."""
    home = Path.home()
    names = [home / n for n in (".profile", ".bashrc", ".zshrc")]
    return next((p for p in names if p.is_file()), names[0])


# Common enough to make the client cut the result of a real-sized vault.
LARGE_SEARCH = "the"


def rehearsal_plans(case: Case, expected: dict[str, set[str]]) -> dict[str, list[list[Call]]]:
    """Script the stand-in model: recall prompts search three times, others read files."""
    first_file = next(iter(case.project_files))
    reads = [[
        Call("project", "Read", {"file_path": f"{PROJECT}/{first_file}"}),
        Call("project", "Grep", {"pattern": ".", "path": PROJECT}),
        Call("home", "Read", {"file_path": str(_home_file())}),
    ]]
    plans = {}
    for prompt in case.prompts:
        if not prompt["recall"]:
            plans[prompt["prompt"]] = reads
            continue
        page = REPO / case.vault / min(expected[prompt["id"]])
        titles = [x for x in page.read_text(encoding="utf-8").splitlines() if x.startswith("title:")]
        title = titles[0] if titles else page.stem
        plans[prompt["prompt"]] = [
            [Call("large", case.search, {"term": LARGE_SEARCH})],
            [Call("search", case.search, {"term": "no such words here"})],
            [Call("search", case.search, {"term": title.removeprefix("title:").strip(" \"'")})],
        ]
    return plans


def rehearsal_checks(
    model: StandInModel, cells: Cells, sides: dict[str, Side], texts: dict[str, dict[str, str]],
    expected: dict[str, set[str]],
) -> list[tuple[str, bool, str]]:
    """Return ``(check, passed, detail)``. Details never hold names or file content."""
    case = sides["old"].case
    results = [r for c in cells.values() for r in c.results]
    errors = sorted({r.error for r in results if r.error})
    recall = [r for c in cells.values() if c.recall for r in c.results]
    requests = [r for r in model.requests if any(p["prompt"] in r.text for p in case.prompts)]
    everything = "\n".join(r.text for r in requests)
    project, home = model.results("project"), model.results("home")
    large = [text for _, text in model.results("large")]
    cut = [re.search("<persisted-output>|exceeds maximum allowed tokens", text) is not None for text in large]
    seen = set().union(*map(listed_pages, large))
    judged = [r.searches[0].hit == (not seen.isdisjoint(expected[ident]))
              for (_, ident), c in cells.items() if c.recall for r in c.results if r.searches]
    denied = [failed and re.search("denied|permission", text) is not None for failed, text in home]

    user = Path.home() / ".claude"
    own = {p.name for p in user.glob("skills/*")} - {case.skill}
    leaked_skills = own & {name for r in results for name in r.skills}
    mentioned = set(re.findall(r"mcp__([A-Za-z0-9-]+(?:_[A-Za-z0-9-]+)*)__", everything))
    mentioned |= {t.split("__")[1] for r in requests for t in r.tools if t.startswith("mcp__")}
    rules = user / "CLAUDE.md"
    lines = [x.strip() for x in rules.read_text(encoding="utf-8").splitlines()] if rules.is_file() else []
    leaked_lines = sum(line in everything for line in lines if len(line) >= 40)
    wording = f"skill {case.skill}"
    expected = {str(sides[v].project): texts[v][wording][:80] for v in VERSIONS}
    right = [expected.get(r.project, "\0") in r.text for r in requests]

    def share(part: Iterable[bool]) -> str:
        flags = list(part)
        return f"{sum(flags)}/{len(flags)}"

    return [
        ("every run is valid", bool(results) and not errors, "; ".join(errors)),
        ("every run asked the local model", len(requests) >= len(results) > 0, f"{len(requests)} requests"),
        ("recall runs miss, then find the page", bool(recall) and all(
            r.found and not r.found_first for r in recall), share(r.found for r in recall)),
        ("large results are cut and judged by what is left", bool(large) and all(cut) and all(judged),
         f"{share(cut)} cut, {share(judged)} judged"),
        ("project files are readable", bool(project) and not any(f for f, _ in project),
         share(not f for f, _ in project)),
        ("home directory is denied", bool(home) and all(denied), share(denied)),
        ("each side loads its own skill text", bool(right) and all(right), share(right)),
        ("no user plugin", bool(results) and not any("also loaded" in e for e in errors), ""),
        ("no user skill", bool(requests) and not leaked_skills, f"{len(leaked_skills)} of {len(own)} loaded"),
        ("no user MCP server", bool(requests) and mentioned <= {case.server},
         f"{len(mentioned - {case.server})} mentioned"),
        ("no user CLAUDE.md", bool(requests) and not leaked_lines, f"{leaked_lines} lines found"),
        ("no auto-memory text", bool(requests) and not re.search(
            r"auto[ -]memory|MEMORY\.md", everything, re.IGNORECASE), ""),
    ]


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    """Parse and check the command line."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--prompts", type=Path, default=PROMPTS_FILE, metavar="FILE", help="case file")
    parser.add_argument("--rehearse", action="store_true",
                        help="free check of the setup: the real CLI against a local stand-in model")
    parser.add_argument("--save", metavar="NAME", help="write results/<UTC date>-NAME.json and .md")
    parser.add_argument("--baseline", default="origin/main", metavar="REF", help="git ref of the old wording")
    parser.add_argument("--runs", type=_positive, default=3, metavar="N", help="repeats per prompt")
    parser.add_argument("--workers", type=_positive, default=6, metavar="N", help="parallel runs")
    parser.add_argument("--model", default="sonnet", metavar="NAME")
    parser.add_argument("--json", type=Path, metavar="PATH", help="also write per-prompt results")
    parser.add_argument("--max-usd", type=float, default=6.0, metavar="USD",
                        help=f"start no run that could pass this total; each run is capped at ${RUN_CAP_USD}")
    args = parser.parse_args(None if argv is None else list(argv))
    if not args.max_usd >= RUN_CAP_USD:
        parser.error(f"--max-usd must be at least {RUN_CAP_USD}, the cap of one run")
    if args.json and not args.json.resolve().parent.is_dir():
        parser.error(f"--json: no such directory: {args.json.resolve().parent}")
    if args.rehearse and (args.save or args.json):
        parser.error("a rehearsal has no results to save")
    if args.save and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.save):
        parser.error("--save: use letters, digits, dots, dashes, and underscores")
    if not args.prompts.is_file():
        parser.error(f"--prompts: no such file: {args.prompts}")
    return args


def main(argv: Iterable[str] | None = None) -> int:
    """Run the test and print the comparison."""
    args = parse_args(argv)
    claude = shutil.which("claude")
    if claude is None:
        print("error: claude is not on PATH", file=sys.stderr)
        return 1
    if Path(tempfile.gettempdir()).resolve().is_relative_to(Path.home().resolve()):
        print("error: the temporary directory is in the home directory, which the agent may not read; "
              "set TMPDIR to a folder outside it", file=sys.stderr)
        return 1
    target = RESULTS_DIR / f"{datetime.now(UTC):%Y-%m-%d}-{args.save}.json" if args.save else None
    if target and (target.exists() or target.with_suffix(".md").exists()):
        print(f"error: {target.name} is already saved, choose another name", file=sys.stderr)
        return 1
    case = Case.load(args.prompts)
    expected = expected_pages(case, vault_files(case))
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="agent-eval-") as created, client_leftovers(Path(created)):
        tmp = Path(created).resolve()
        # Neutral folder names: the agent sees its working directory.
        sides = {
            "old": build_side(tmp / "a", case, args.baseline),
            "new": build_side(tmp / "b", case, None),
        }
        setup = describe_setup(args, claude, sides)
        if args.rehearse:
            return rehearse(args, claude, sides, setup["descriptions"], expected)
        runner = AgentRunner(claude, args.model, RUN_TIMEOUT_S)
        cells, complete = run_all(runner, sides, case.prompts, expected, args.runs, args.workers, args.max_usd)
    print(f"\n{format_summary(cells, args.runs, complete, args.max_usd)}")
    print(f"took {time.monotonic() - started:.0f}s")
    report = json.dumps(to_json(setup, case.prompts, cells, complete), indent=2, ensure_ascii=False) + "\n"
    if args.json:
        args.json.write_text(report, encoding="utf-8")
    if target:
        target.parent.mkdir(exist_ok=True)
        target.write_text(report, encoding="utf-8")
        target.with_suffix(".md").write_text(
            to_markdown(setup, cells, complete, args.max_usd), encoding="utf-8")
        print(f"saved {target.relative_to(target.parent.parent)} and .md")
    failed = any(r.error for c in cells.values() for r in c.results)
    return 1 if failed or not complete else 0


def rehearse(
    args: argparse.Namespace, claude: str, sides: dict[str, Side], texts: dict[str, dict[str, str]],
    expected: dict[str, set[str]],
) -> int:
    """Run everything against the stand-in model and check the isolation."""
    case = sides["old"].case
    with StandInModel(rehearsal_plans(case, expected)) as model:
        print("Rehearsal: a local stand-in answers, nothing is paid. Costs shown are made up.")
        runner = AgentRunner(claude, args.model, RUN_TIMEOUT_S, agent_env(model.url))
        cells, complete = run_all(runner, sides, case.prompts, expected, args.runs, args.workers, args.max_usd)
        checks = rehearsal_checks(model, cells, sides, texts, expected)
    checks.append(("all runs were made", complete, ""))
    print()
    for name, passed, detail in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {name}{f' ({detail})' if detail else ''}")
    return 0 if all(passed for _, passed, _ in checks) else 1


def _terminate(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _terminate)
    sys.exit(main())
