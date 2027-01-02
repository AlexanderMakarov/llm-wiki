"""Agent eval harness, driven by a fake ``claude``: no AI call, no real vault.

@spec: 394-agent-recall-adoption
"""

from __future__ import annotations

import csv
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from llmwiki.mcp import server as mcp_server

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "agent_eval" / "run.py"

SEARCH = "mcp__llmwiki__wiki_search"
READ_PAGE = "mcp__llmwiki__wiki_read_page"
SKILL_CALL = ("Skill", {"skill": "llmwiki-query"})
PAGE = "wiki/sources/answer.md"
DEMO = SCRIPT.parents[2] / "demo"
HIT = f"1 page(s) matching 'x':\n\n{PAGE} — Answer\n  :9: x\n"
MISS = "0 page(s) matching 'x':\n"

# Plays the events found under the longest scenario key contained in the prompt,
# and logs how it was called.
FAKE_CLAUDE = f"""#!{sys.executable}
import json, os, subprocess, sys, time
from pathlib import Path

if sys.argv[1:] == ["--version"]:
    print("9.9.9 (Fake)")
    sys.exit()
root = Path(os.environ["FAKE_ROOT"])
prompt = sys.argv[sys.argv.index("-p") + 1]
scenarios = json.loads((root / "scenarios.json").read_text())
plan = scenarios[max((k for k in scenarios if k in prompt), key=len)]
version = Path.cwd().parent.name
if version in plan:
    plan = plan[version]


def log(kind):
    entry = {{"kind": kind, "prompt": prompt, "cwd": os.getcwd(), "argv": sys.argv[1:],
             "nested": "CLAUDECODE" in os.environ,
             "memory_off": os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY"), "at": time.monotonic()}}
    # Renamed into place: the harness may kill this process in mid-write.
    part = root / f"{{os.getpid()}}-{{kind}}.part"
    part.write_text(json.dumps(entry))
    part.rename(part.with_suffix(".call"))


log("start")
if plan.get("child"):
    child = subprocess.Popen(["sleep", "60"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    (root / "child.pid").write_text(str(child.pid))
for event in plan["events"]:
    print(json.dumps(event), flush=True)
time.sleep(plan.get("sleep", 0))
log("end")
sys.stderr.write(plan.get("stderr", ""))
sys.exit(plan.get("exit", 0))
"""


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("agent_eval_run", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    # Python puts a script's own folder on the path; loading it here does not.
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPT.parent))
    return module


def make_case(mod, **changed):
    fields = {"skill": "llmwiki-query", "server": "llmwiki", "search_tool": "wiki_search",
              "page_tool": "wiki_read_page", "project_files": {"README.md": "x"}, "vault": "demo", "prompts": []}
    return mod.Case(**{**fields, **changed})


def init(status="connected", skills=("llmwiki-query",), others=(), plugins=()):
    servers = [{"name": "llmwiki", "status": status}, *({"name": n, "status": "connected"} for n in others)]
    return {"type": "system", "subtype": "init", "skills": list(skills),
            "mcp_servers": servers, "plugins": list(plugins)}


def message(ident, *tools, usage=None, model="claude-sonnet-5-6"):
    """One assistant event. A tool is a name, or a name with its input; ids are ``<message>-<n>``."""
    content = [{"type": "tool_use", "id": f"{ident}-{n}", "name": t if isinstance(t, str) else t[0],
                "input": {} if isinstance(t, str) else t[1]} for n, t in enumerate(tools)]
    return {"type": "assistant", "message": {
        "id": ident, "model": model, "content": content, "usage": usage or {}}}


def returned(call_id, text, is_error=False):
    return {"type": "user", "message": {"content": [{
        "type": "tool_result", "tool_use_id": call_id, "is_error": is_error,
        "content": [{"type": "text", "text": text}]}]}}


def search(ident, term, text):
    """A search and its result."""
    return [message(ident, (SEARCH, {"term": term})), returned(f"{ident}-0", text)]


def call(ident, name, given, text="text", is_error=False):
    return [message(ident, (name, given)), returned(f"{ident}-0", text, is_error)]


def done(cost=0.01, **extra):
    return {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": cost, **extra}


LOOKS = {"events": [init(), message("m1", SKILL_CALL), *search("m2", "answer", HIT), done()]}
IGNORES = {"events": [init(), message("m1"), done()]}


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Put the fake on PATH. Returns ``(set_scenarios, read_calls)``."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "claude"
    exe.write_text(FAKE_CLAUDE, encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_ROOT", str(tmp_path))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("HOME", str(tmp_path / "home" / "zebediah"))

    def scenarios(plans):
        (tmp_path / "scenarios.json").write_text(json.dumps(plans), encoding="utf-8")

    def calls(kind="start"):
        entries = [json.loads(p.read_text()) for p in tmp_path.glob(f"*-{kind}.call")]
        return sorted(entries, key=lambda e: e["at"])

    return scenarios, calls


@pytest.fixture
def sides(mod, tmp_path):
    """Two bare sides, enough where the MCP server itself is not under test."""
    made = {}
    for version, name in (("old", "a"), ("new", "b")):
        project = tmp_path / name / "project"
        project.mkdir(parents=True)
        made[version] = mod.Side(make_case(mod), project, tmp_path / name / "vault", tmp_path / name / "mcp.json")
    return made


@pytest.fixture
def bare_sides(mod, monkeypatch):
    """Skip the package copies and server starts where they are not under test."""
    def build(root, case, _baseline):
        project = root / "project"
        project.mkdir(parents=True)
        return mod.Side(case, project, root / "vault", root / "mcp.json")

    monkeypatch.setattr(mod, "build_side", build)
    monkeypatch.setattr(mod, "descriptions", lambda _side: {"skill llmwiki-query": "text"})


def run_one(mod, fake, sides, plan, timeout=20.0, pages=()):
    fake[0]({"": plan})
    return mod.AgentRunner("claude", "sonnet", timeout).run("question", sides["new"], pages)


# --- trigger detection ---------------------------------------------------


@pytest.mark.parametrize(("events", "looked", "first"), [
    ([message("m1", SKILL_CALL), message("m2", SEARCH)], True, "skill"),
    ([message("m1", SEARCH)], True, "tool"),
    ([message("m1", READ_PAGE)], True, "tool"),
    ([message("m1", ("Skill", {"skill": "other"})), done()], False, None),
    ([message("m1", "Read"), message("m2", "Grep"), message("m3", SEARCH)], True, "tool"),
    ([message("m1", "Read"), message("m2", *["Grep"] * 7), message("m3", SEARCH)], False, None),
    ([message("m1", *["ToolSearch"] * 4), message("m2", SEARCH)], True, "tool"),
    ([message("m1", "Read", "Read", "Read", SEARCH)], True, "tool"),
    ([message("m1", "Read"), message("m1", "Read"), message("m1", "Read"), message("m1", SEARCH)], True, "tool"),
    ([done()], False, None),
])
def test_what_counts_as_looking_in_the_wiki(mod, fake, sides, events, looked, first):
    result = run_one(mod, fake, sides, {"events": [init(), *events]})
    assert (result.error, result.looked, result.first) == (None, looked, first)


@pytest.mark.parametrize(("plan", "reason"), [
    ({"events": [init("failed"), message("m1", SEARCH)]}, "MCP server not connected (status: failed)"),
    ({"events": [init(others=["calendar"]), message("m1", SEARCH)]}, "not isolated, also loaded: calendar"),
    ({"events": [init(plugins=[{"name": "extra", "source": "extra@market"}]), message("m1", SEARCH)]}, "extra"),
    ({"events": [init(skills=())]}, "skill llmwiki-query not loaded"),
    ({"events": [init(), message("m1")], "exit": 3, "stderr": "boom"}, "exit code 3 boom"),
    ({"events": [init(), done()], "exit": 1}, "exit code 1"),
    ({"events": [init(), done(is_error=True, result="login needed")]}, "login needed"),
    ({"events": [init(), done(subtype="error_max_budget_usd")]}, "error_max_budget_usd"),
    ({"events": [init(), message("m1", "Read")]}, "ended without a result"),
    ({"events": [done()]}, "no init event"),
])
def test_failed_run_is_an_error_not_a_miss(mod, fake, sides, plan, reason):
    result = run_one(mod, fake, sides, plan)
    assert reason in result.error


def test_builtin_plugin_is_accepted(mod, fake, sides):
    events = [init(plugins=[{"name": "core", "source": "core@builtin"}]), message("m1", SEARCH)]
    assert run_one(mod, fake, sides, {"events": events}).error is None


# --- did it find the page ------------------------------------------------


def words(result):
    return [(s.words, s.hit) for s in result.searches]


@pytest.mark.parametrize(("events", "searched", "found", "found_first"), [
    # Found at once; what follows is never read.
    ([*search("m1", "a", HIT), *search("m2", "b", MISS)], [("a", True)], True, True),
    ([*search("m1", "long phrase", MISS), *search("m2", "a", HIT)], [("long phrase", False), ("a", True)], True, False),
    # Three misses end the run.
    ([x for n in "abcd" for x in search(n, n, MISS)], [("a", False), ("b", False), ("c", False)], False, False),
    # A search that failed is a miss even if the page is named in the error.
    ([message("m1", (SEARCH, {"term": "a"})), returned("m1-0", PAGE, is_error=True), done()], [("a", False)], False, False),
    ([message("m1", (SEARCH, {"question": "why", "mode": "extract"})), returned("m1-0", HIT)], [("why", True)], True, True),
    # Opening the page counts, opening another one or failing to open it does not.
    ([*call("m1", READ_PAGE, {"path": PAGE})], [], True, False),
    ([*call("m1", READ_PAGE, {"path": "wiki/index.md"}), *search("m2", "a", HIT)], [("a", True)], True, True),
    ([*call("m1", READ_PAGE, {"path": PAGE}, is_error=True), done()], [], False, False),
    # Eight other calls after a lookup end the run; those before it do not count.
    ([message("m0", *["Todo"] * 7), message("m1", SKILL_CALL), message("m2", "Todo"), *search("m3", "a", HIT)],
     [("a", True)], True, True),
    ([message("m1", SKILL_CALL), message("m2", *["Todo"] * 8), *search("m3", "a", HIT)], [], False, False),
])
def test_finding_the_page(mod, fake, sides, events, searched, found, found_first):
    result = run_one(mod, fake, sides, {"events": [init(), *events]}, pages=[PAGE])
    assert result.error is None and result.looked
    assert (words(result), result.found, result.found_first) == (searched, found, found_first)


@pytest.mark.parametrize(("text", "hit"), [
    (f"{PAGE} — Answer\n  :9: x", True),
    (f"## `{PAGE}` (score: 2.0)\n", True),
    (json.dumps({"pages": [{"path": PAGE}]}, indent=2), True),
    ("1 pages tagged 'x':\n\n  sources/answer.md  — Answer\n", True),
    ("Pages:\n\n  0.90  sources/answer.md  — Answer\n", True),
    # The page is only quoted by another one, or is a different page.
    (f"wiki/index.md — Index\n  :3: see {PAGE} — Answer\n", False),
    (f"{PAGE}.md — Copy\n", False),
    ("wiki/sources/answer.md-old/x.md — Other\n", False),
    (f"archive/{PAGE} — Old\n", False),
    # The client cut the result: before the page, inside its path, or after it.
    ("<persisted-output>\nOutput too large. Preview:\nwiki/a.md — A\n...\n</persisted-output>", False),
    (f"<persisted-output>\nPreview:\nwiki/a.md — A\n{PAGE[:-4]}\n...\n</persisted-output>", False),
    (f"<persisted-output>\nPreview:\n{PAGE} — Answer\n...\n</persisted-output>", True),
    ("Error: result (405,048 characters) exceeds maximum allowed tokens. Output has been saved to x.txt.", False),
])
def test_a_page_counts_only_if_the_result_lists_it(mod, fake, sides, text, hit):
    result = run_one(mod, fake, sides, {"events": [init(), *search("m1", "a", text), done()]}, pages=[PAGE])
    assert words(result) == [("a", hit)]


def test_parallel_searches_are_matched_to_their_own_results(mod, fake, sides):
    events = [init(), message("m1", (SEARCH, {"term": "a"}), (SEARCH, {"term": "b"})),
              returned("m1-1", MISS), returned("m1-0", HIT)]
    assert words(run_one(mod, fake, sides, {"events": events}, pages=[PAGE])) == [("a", True), ("b", False)]


@pytest.mark.parametrize(("calls", "looked", "ended"), [
    (8, False, "stopped after 8 other tool calls"),
    (7, True, "found"),
])
def test_a_late_lookup_counts_until_the_call_limit(mod, fake, sides, calls, looked, ended):
    events = [init(), message("m1", *["Read"] * calls), *search("m2", "a", HIT)]
    result = run_one(mod, fake, sides, {"events": events}, pages=[PAGE])
    assert (result.error, result.looked, result.ended) == (None, looked, ended)


@pytest.mark.parametrize("given", [{}, {"query": "a phrase"}, {"include_raw": True}])
def test_a_blank_search_call_is_not_a_failed_first_search(mod, fake, sides, given):
    blank = [message("m0", (SEARCH, given)), returned("m0-0", "term is required", is_error=True)]
    result = run_one(mod, fake, sides, {"events": [init(), *blank, *search("m1", "a", HIT)]}, pages=[PAGE])
    assert (result.looked, result.found, result.found_first, result.blank_searches) == (True, True, True, 1)


@pytest.mark.parametrize("given", [{"list_sources": True}, {"mode": "filter", "filter_by": "tag"}])
def test_modes_without_a_search_word_are_not_blank(mod, given):
    assert not mod.Search(given).blank


@pytest.mark.parametrize(("tool", "key", "target", "looked", "found"), [
    ("Read", "file_path", PAGE, True, True),
    ("Read", "file_path", "wiki/index.md", True, False),
    ("Glob", "pattern", "**/*.md", True, False),
    ("Grep", "path", "wiki", True, False),
    ("Read", "file_path", "../project/README.md", False, False),
])
def test_reading_vault_files_is_a_lookup(mod, fake, sides, tool, key, target, looked, found):
    given = {key: f"{sides['new'].vault}/{target}"}
    result = run_one(mod, fake, sides, {"events": [init(), *call("m1", tool, given), done()]}, pages=[PAGE])
    assert (result.error, result.looked, result.found) == (None, looked, found)


@pytest.mark.parametrize(("denied", "expected"), [(True, None), (False, "home directory")])
def test_reading_the_home_directory_spoils_the_run(mod, fake, sides, denied, expected):
    events = [init(), *call("m1", "Read", {"file_path": "~/notes.md"}, is_error=denied), done()]
    error = run_one(mod, fake, sides, {"events": events}, pages=[PAGE]).error
    assert error is None if expected is None else expected in error


def test_timeout_is_an_error_and_keeps_its_tokens(mod, fake, sides):
    usage = {"input_tokens": 1_000_000}
    result = run_one(mod, fake, sides, {"events": [init(), message("m1", usage=usage)], "sleep": 30}, timeout=1.0)
    assert "timed out" in result.error
    assert result.tokens["input"] == 1_000_000


def test_early_stop_kills_child_processes(mod, fake, sides, tmp_path):
    started = time.monotonic()
    result = run_one(mod, fake, sides, {"events": [init(), message("m1", SEARCH)], "sleep": 30, "child": True})
    assert result.looked and time.monotonic() - started < 10
    pid = (tmp_path / "child.pid").read_text()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = subprocess.run(["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True).stdout.strip()
        if not state or state.startswith("Z"):
            return
        time.sleep(0.02)
    pytest.fail("the child outlived the stopped run")


# --- tokens and cost ------------------------------------------------------

USAGE = {"input_tokens": 8, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 3000, "output_tokens": 1}


def test_stopped_run_counts_each_message_once_and_leaves_the_rest_unknown(mod, fake, sides):
    events = [init(), message("m1", "Read", usage=USAGE), message("m1", "Grep", usage=USAGE),
              message("m2", SEARCH, usage={**USAGE, "cache_creation_input_tokens": 0})]
    result = run_one(mod, fake, sides, {"events": events})
    # The output count in a message is taken before the output is written.
    assert result.tokens == {"input": 16, "cache_write": 200, "cache_read": 6000}
    assert "output" not in result.tokens and result.cost is None


def test_finished_run_takes_tokens_and_cost_from_the_agent(mod, fake, sides):
    events = [init(), message("m1", usage=USAGE), done(cost=0.05, usage={**USAGE, "output_tokens": 900})]
    result = run_one(mod, fake, sides, {"events": events})
    assert result.tokens == {"input": 8, "cache_write": 200, "cache_read": 3000, "output": 900}
    assert result.cost == pytest.approx(0.05)


# --- scheduling and budget -----------------------------------------------


def prompt(ident):
    return {"id": ident, "recall": True, "cue": "none", "prompt": ident, "pages": [PAGE]}


def test_other_repeats_wait_for_the_first_one(mod, fake, sides):
    scenarios, calls = fake
    scenarios({"": {**IGNORES, "sleep": 0.15}})
    runner = mod.AgentRunner("claude", "sonnet", 20.0)
    cells, complete = mod.run_all(runner, sides, [prompt("one"), prompt("two")], {}, 3, 6, 10**9)
    assert complete and all(len(c.results) == 3 for c in cells.values())
    starts, ends = calls(), calls("end")
    for cwd, text in {(c["cwd"], c["prompt"]) for c in starts}:
        begun = sorted(c["at"] for c in starts if (c["cwd"], c["prompt"]) == (cwd, text))
        first_end = min(c["at"] for c in ends if (c["cwd"], c["prompt"]) == (cwd, text))
        assert begun[1] >= first_end
    assert min(c["at"] for c in ends) > sorted(c["at"] for c in starts)[1], "different prompts run in parallel"


def test_old_and_new_are_interleaved(mod, fake, sides):
    scenarios, calls = fake
    scenarios({"": IGNORES})
    mod.run_all(mod.AgentRunner("claude", "sonnet", 20.0), sides, [prompt("one"), prompt("two")], {}, 1, 1, 10**9)
    assert [Path(c["cwd"]).parent.name for c in calls()] == ["a", "b", "a", "b"]


def test_no_run_starts_once_the_tokens_are_used(mod, fake, sides):
    scenarios, calls = fake
    scenarios({"": {"events": [init(), done(usage={"cache_read_input_tokens": 100})]}})
    runner = mod.AgentRunner("claude", "sonnet", 20.0)
    cells, complete = mod.run_all(runner, sides, [prompt("one"), prompt("two")], {}, 3, 1, 250)
    assert not complete
    assert len(calls()) == 3, "100 and 200 are below the limit, 300 is not"
    assert "PARTIAL" in mod.format_summary(cells, 3, complete, 250)


# --- report --------------------------------------------------------------


def test_report_counts_runs_and_leaves_errors_out(mod):
    def run(*searched, **kw):
        return mod.RunResult(first="tool", searches=[mod.Search({"term": t}, h) for t, h in searched], **kw)

    missed = mod.RunResult(tokens=mod.Counter(input=1000, output=5), cost=0.25)
    broken = mod.RunResult(first="tool", error="x")
    cells = {
        ("old", "a"): mod.Cell(True, "none", [missed, broken]),
        ("new", "a"): mod.Cell(True, "none", [run(("alpha", True), found=True), run(("two words", False), ("beta", True), found=True), missed, missed]),
        ("old", "b"): mod.Cell(True, "past", [broken]),
        ("new", "b"): mod.Cell(True, "past", [run(("gamma", False)), run(("gamma", False))]),
        ("old", "c"): mod.Cell(False, None, [missed]),
        ("new", "c"): mod.Cell(False, None, [run(("delta", None)), missed]),
    }
    rows = {line.split("  ")[0]: line.split("  ", 1)[1].split() for line in mod.format_table(cells).splitlines()}
    assert rows["recall, all"] == ["0%", "(0/1)", "67%", "(4/6)", "n/a", "50%", "(2/4)", "n/a", "25%", "(1/4)"]
    assert rows["recall, cue: none"] == ["0%", "(0/1)", "50%", "(2/4)", "n/a", "100%", "(2/2)", "n/a", "50%", "(1/2)"]
    assert rows["recall, cue: past"][:2] == ["n/a", "100%"]
    assert rows["near-miss"] == ["0%", "(0/1)", "50%", "(1/2)", "-", "-", "-", "-"]

    text = mod.format_summary(cells, 4, True, 10**9)
    assert 'new: looked 50% (2/4), found 100% (2/2): "alpha"* | "two words", "beta"*' in text
    assert "left out of the percentages: old b" in text
    assert "new tokens: input 3,000, cache_write 0, cache_read 0, output 15" in text
    assert "$1.25 for 5 of 12 runs" in text


# --- the whole command ---------------------------------------------------


def test_command_compares_old_and_new(mod, fake, capsys):
    scenarios, calls = fake
    data = json.loads(mod.PROMPTS_FILE.read_text(encoding="utf-8"))
    case = mod.Case.load(mod.PROMPTS_FILE)
    pages = mod.expected_pages(case, mod.vault_files(case))

    # The old wording never looks; the new one looks exactly when it should.
    def looks(asked):
        return {"events": [init(), message("m1", SKILL_CALL), *search("m2", "word", min(pages[asked["id"]])), done()]}

    scenarios({p["prompt"]: {"a": IGNORES, "b": looks(p) if p["recall"] else IGNORES} for p in data["prompts"]})
    code = mod.main(["--baseline", "HEAD", "--runs", "1"])
    text = capsys.readouterr().out
    assert code == 0, text
    table = [line.split() for line in text.splitlines()]
    assert ["recall,", "all", "0%", "(0/10)", "100%", "(10/10)", "n/a", "100%", "(10/10)", "n/a", "100%", "(10/10)"] in table
    assert ["near-miss", "0%", "(0/10)", "0%", "(0/10)", "-", "-", "-", "-"] in table

    assert len(calls()) == 40
    assert len({c["cwd"] for c in calls()}) == 2, "one shared project per version"
    for made in calls():
        assert not made["nested"] and made["memory_off"] == "1"
        argv = made["argv"]
        assert argv[argv.index("--setting-sources") + 1] == "project"
        assert "--strict-mcp-config" in argv and "--max-budget-usd" in argv
        allowed = argv[argv.index("--allowedTools") + 1].split(",")
        assert not {"Read", "Grep", "Glob"} & set(allowed), "no blanket file access"
        assert "Read(~/**)" in argv[argv.index("--disallowedTools") + 1].split(",")
        assert not Path(made["cwd"]).exists(), "temporary projects are removed"


def test_command_fails_when_runs_fail(mod, fake, bare_sides, capsys):
    fake[0]({"": {"events": [init("failed")]}})
    assert mod.main(["--baseline", "HEAD", "--runs", "1"]) == 1
    text = capsys.readouterr().out
    assert "errors 20" in text and "n/a" in text


def test_command_fails_when_budget_ends_it(mod, fake, bare_sides, capsys):
    fake[0]({"": {"events": [init(), done(usage=USAGE)]}})
    assert mod.main(["--baseline", "HEAD", "--runs", "1", "--max-tokens", "10"]) == 1
    assert "PARTIAL" in capsys.readouterr().out


@pytest.mark.parametrize("baseline", ["HEAD", None])
def test_server_reads_only_the_temporary_vault(mod, tmp_path, baseline):
    case = make_case(mod)
    side = mod.build_side(tmp_path / "side", case, baseline)
    # A page only the temporary vault has.
    (side.vault / "wiki/concepts/Zanzibarite.md").write_text("zanzibarite is blue\n", encoding="utf-8")
    texts = mod.descriptions(side)
    assert set(texts) == {"skill llmwiki-query", "tool wiki_search", "tool wiki_read_page"} and all(texts.values())
    assert (side.project / ".claude/skills/llmwiki-query/SKILL.md").is_file()
    server = json.loads(side.mcp_config.read_text())["mcpServers"]["llmwiki"]

    def ask(ident, method, params):
        return json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})

    requests = "\n".join([
        ask(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {}}),
        ask(2, "tools/call", {"name": "wiki_search", "arguments": {"term": "zanzibarite"}}),
        ask(4, "tools/call", {"name": "wiki_search", "arguments": {"question": "zanzibarite"}}),
        ask(3, "tools/call", {"name": "wiki_read_page", "arguments": {"path": "wiki/concepts/Zanzibarite.md"}}),
    ])
    done_ = subprocess.run([server["command"], *server["args"]], input=requests + "\n", capture_output=True,
                           text=True, cwd=side.project, env={**os.environ, **server["env"]}, timeout=30)
    replies = {r.get("id"): r for r in map(json.loads, done_.stdout.splitlines())}
    for ident in (2, 4):
        listed = mod.listed_pages(replies[ident]["result"]["content"][0]["text"])
        assert "wiki/concepts/Zanzibarite.md" in listed
    assert "zanzibarite is blue" in json.dumps(replies[3]["result"])
    assert not (DEMO / "wiki/concepts/Zanzibarite.md").exists()


@pytest.mark.parametrize("fmt", ["text", "json"])
def test_every_result_of_a_real_term_search_counts_as_listed(mod, tmp_path, monkeypatch, fmt):
    concepts = tmp_path / "wiki" / "concepts"
    concepts.mkdir(parents=True)
    for n in range(12):
        title = f'title: "Кварц {n}"\n' if n % 2 else ""
        (concepts / f"P{n:02d}.md").write_text(
            f"---\n{title}type: concept\n---\nquartz, see wiki/concepts/Quoted.md\nquartz\nquartz\n",
            encoding="utf-8")
    monkeypatch.setattr(mcp_server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(mcp_server, "TELEMETRY_ENABLED", False)
    listed = [
        mod.listed_pages(mcp_server.handle_tools_call({
            "name": "wiki_search", "arguments": {"term": "quartz", "format": fmt, "offset": offset},
        })["content"][0]["text"])
        for offset in (0, 10)
    ]
    assert listed[0] == {f"wiki/concepts/P{n:02d}.md" for n in range(10)}
    assert listed[1] == {"wiki/concepts/P10.md", "wiki/concepts/P11.md"}


def test_both_sides_get_the_tracked_demo_pages(mod, tmp_path):
    case = make_case(mod)
    copies = []
    for name, baseline in (("a", "HEAD"), ("b", None)):
        vault = mod.build_side(tmp_path / name, case, baseline).vault
        copies.append({str(p.relative_to(vault)): p.read_bytes() for p in vault.rglob("*") if p.is_file()})
    assert copies[0] == copies[1]
    assert "wiki/index.md" in copies[0] and any(p.startswith("raw/sessions/") for p in copies[0])
    assert {p.split("/")[0] for p in copies[0]} == {"wiki", "raw"}


@pytest.mark.parametrize(("pattern", "expected"), [
    ("wiki/sources/*/*-totals.md", {"wiki/sources/app/2026-01-02-totals.md", "wiki/sources/web/2026-01-03-totals.md"}),
    ("wiki/sources/app/*-totals.md", {"wiki/sources/app/2026-01-02-totals.md"}),
    ("wiki/*-totals.md", None),
    ("sources/app/*-totals.md", None),
])
def test_page_patterns(mod, pattern, expected):
    files = ["wiki/index.md", "wiki/sources/app/2026-01-02-totals.md", "wiki/sources/web/2026-01-03-totals.md"]
    case = make_case(mod, prompts=[{"id": "ask", "recall": True, "prompt": "x", "pages": [pattern]}])
    if expected:
        assert mod.expected_pages(case, files) == {"ask": expected}
    else:
        with pytest.raises(SystemExit, match="ask"):
            mod.expected_pages(case, files)


def test_unmatched_pattern_stops_before_any_run(mod, fake, tmp_path):
    case_file = tmp_path / "bad.json"
    fields = {**vars(make_case(mod)), "prompts": [
        {"id": "ask", "recall": True, "cue": "none", "prompt": "x", "pages": ["wiki/nothing-*.md"]}]}
    case_file.write_text(json.dumps(fields), encoding="utf-8")
    with pytest.raises(SystemExit, match="nothing"):
        mod.main(["--baseline", "HEAD", "--prompts", str(case_file)])
    assert fake[1]() == []


def test_client_leftovers_of_this_test_only_are_removed(mod, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    work = tmp_path / "agent-eval-x_1"
    munged = "".join(c if c.isalnum() else "-" for c in str(work))
    projects = tmp_path / "config" / "projects"
    mine, other = projects / f"{munged}-a-project", projects / "-home-other-project"
    for folder in (mine, other):
        (folder / "session").mkdir(parents=True)
    with mod.client_leftovers(work):
        assert mine.exists()
    assert not mine.exists() and other.exists()


# --- saved results -------------------------------------------------------


@pytest.fixture
def saving(mod, fake, tmp_path, monkeypatch):
    """Save to a temporary file, for a case with one prompt of each kind."""
    monkeypatch.setattr(mod, "RESULTS_FILE", tmp_path / "results.csv")
    monkeypatch.setattr(mod.getpass, "getuser", lambda: "zebediah")
    monkeypatch.setattr(mod.socket, "gethostname", lambda: "quokkabox.example")
    case_file = tmp_path / "tiny.json"
    case_file.write_text(json.dumps({
        "skill": "llmwiki-query", "server": "llmwiki", "search_tool": "wiki_search", "page_tool": "wiki_read_page",
        "project_files": {"README.md": "x"}, "vault": "demo",
        "prompts": [{"id": "ask", "recall": True, "cue": "none", "prompt": "where is it", "pages": ["wiki/index.md"]},
                    {"id": "skip", "recall": False, "prompt": "what is SAM"}]}), encoding="utf-8")

    def run(*extra, name="try"):
        code = mod.main(["--baseline", "HEAD", "--runs", "1", "--prompts", str(case_file), "--save", name, *extra])
        with mod.RESULTS_FILE.open(encoding="utf-8", newline="") as file:
            return code, list(csv.DictReader(file))

    return fake[0], run


def test_saved_rows_describe_each_run(saving, bare_sides):
    scenarios, run = saving
    looks = {"events": [init(), message("m1", (SEARCH, {}), usage=USAGE), returned("m1-0", "no term", is_error=True),
                        *search("m2", "two words", MISS), *search("m3", "answer", "wiki/index.md — Index\n"), done()]}
    scenarios({"where is it": looks, "what is SAM": {"events": [
        init(), message("m1", usage=USAGE), done(cost=0.05, usage={**USAGE, "output_tokens": 900})]}})
    code, rows = run()
    assert code == 0
    assert [(r["version"], r["prompt"], r["group"], r["cue"], r["run"]) for r in rows] == [
        ("old", "ask", "recall", "none", "1"), ("new", "ask", "recall", "none", "1"),
        ("old", "skip", "near-miss", "", "1"), ("new", "skip", "near-miss", "", "1")]
    ask, skip = rows[0], rows[2]
    assert (ask["test"], ask["case"], ask["model"], ask["claude_version"], ask["partial"]) == (
        "try", "tiny", "claude-sonnet-5-6", "9.9.9 (Fake)", "no")
    assert (ask["looked"], ask["first"], ask["found"], ask["found_first_search"], ask["blank_searches"], ask["ended"]) == (
        "yes", "tool", "yes", "no", "1", "found")
    assert ask["searches"] == "{} | two words | answer*"
    assert (ask["input_tokens"], ask["output_tokens"], ask["cost_usd"]) == ("8", "", ""), "unknown for a stopped run"
    assert (skip["looked"], skip["found"], skip["output_tokens"], skip["cost_usd"]) == ("no", "", "900", "0.05")


def test_saved_ref_names_the_commit_and_uncommitted_changes(mod, saving, bare_sides, monkeypatch):
    scenarios, run = saving
    scenarios({"": IGNORES})
    status = {"text": ""}
    monkeypatch.setattr(mod, "_git", lambda *args: status["text"] if args[0] == "status" else f"sha-{args[-1]}")
    refs = {r["version"]: r["ref"] for r in run(name="clean")[1]}
    assert refs == {"old": "sha-HEAD^{commit}", "new": "sha-HEAD"}
    status["text"] = " M file"
    assert [r["ref"] for r in run(name="dirty")[1] if r["test"] == "dirty" and r["version"] == "new"] == [
        "sha-HEAD+dirty"] * 2


def test_saved_rows_hold_no_machine_details(mod, saving, bare_sides, tmp_path):
    scenarios, run = saving
    session = "0b9f6a52-1c1e-4c57-9d0e-3f1a2b3c4d5e"
    scenarios({
        "where is it": {"events": [init(), *search("m1", f"zebediah {tmp_path}/home/zebediah/notes.md", MISS), done()]},
        "what is SAM": {"events": [init(), done(
            is_error=True, result=f"{session} /home/zebediah/x /tmp/abc/y on quokkabox for Zebediah")]},
    })
    code, rows = run()
    assert code == 1
    assert [r["looked"] for r in rows if r["error"]] == ["", ""], "a failed run has no outcome"
    assert "[path] on [host] for [user]" in rows[-1]["error"]
    text = mod.RESULTS_FILE.read_text(encoding="utf-8").lower()
    for secret in ("zebediah", "quokkabox", session, str(tmp_path), "/home/", "/tmp/", str(SCRIPT.parents[2])):
        assert secret.lower() not in text


def test_partial_test_is_marked(saving, bare_sides):
    scenarios, run = saving
    scenarios({"": {"events": [init(), done(usage=USAGE)]}})
    code, rows = run("--max-tokens", "10", "--workers", "1")
    assert code == 1 and [r["partial"] for r in rows] == ["yes"]


def test_tests_are_added_and_a_used_name_is_refused_before_any_run(mod, saving, bare_sides, fake):
    scenarios, run = saving
    scenarios({"": IGNORES})
    run()
    assert [r["test"] for r in run(name="second")[1]] == ["try"] * 4 + ["second"] * 4
    made, saved = len(fake[1]()), mod.RESULTS_FILE.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="already saved"):
        run()
    mod.check_free("try", "another-case")
    assert (len(fake[1]()), mod.RESULTS_FILE.read_text(encoding="utf-8")) == (made, saved)


def test_committed_results_have_the_columns_the_script_writes(mod):
    mod.check_free("a name nobody used", "recall")


def test_rehearsal_cannot_be_saved(mod):
    with pytest.raises(SystemExit):
        mod.parse_args(["--rehearse", "--save", "x"])


# --- rehearsal -----------------------------------------------------------


def test_rehearsal_environment_cannot_reach_a_paid_api(mod, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
                 "CLAUDE_CODE_USE_BEDROCK", "https_proxy"):
        monkeypatch.setenv(name, "real")
    env = mod.agent_env("http://127.0.0.1:1234")
    assert "real" not in env.values()
    assert env["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:1234"
    assert mod.agent_env()["ANTHROPIC_API_KEY"] == "real", "a paid run keeps the login"


def post(url, body):
    request = urllib.request.Request(f"{url}/v1/messages?beta=true", json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=10) as reply:
        lines = reply.read().decode().splitlines()
    return [json.loads(x.removeprefix("data: ")) for x in lines if x.startswith("data: ")]


@pytest.fixture
def rehearsed(mod, tmp_path, monkeypatch):
    """A function that plays both sides of a rehearsal and returns the checks by name."""
    home = tmp_path / "home"
    (home / ".claude" / "skills" / "my-own-skill").mkdir(parents=True)
    (home / ".claude" / "CLAUDE.md").write_text("Always answer in the style of a ship's captain.\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    expected = {"ask": {"wiki/index.md"}}
    case = make_case(mod, prompts=[
        {"id": "ask", "recall": True, "cue": "none", "prompt": "where is it", "pages": ["wiki/index.md"]},
        {"id": "skip", "recall": False, "prompt": "what is SAM"}])
    sides = {v: mod.Side(case, tmp_path / v, tmp_path / "vault", tmp_path / "mcp.json") for v in mod.VERSIONS}
    texts = {v: {"skill llmwiki-query": f"{v} wording"} for v in mod.VERSIONS}

    def play(extra="", home_reply=(True, "denied by your permission settings"), large="<persisted-output>", skills=(), tools=()):
        cells = {}
        with mod.StandInModel(mod.rehearsal_plans(case, expected)) as model:
            for version, asked in ((v, p) for v in mod.VERSIONS for p in case.prompts):
                system = f"Primary working directory: {sides[version].project}\n{version} wording\n{extra}"
                talk = [{"role": "user", "content": asked["prompt"]}]
                body = {"model": "m", "system": system, "messages": talk, "tools": [{"name": t} for t in tools]}
                while used := [e["content_block"] for e in post(model.url, body)
                               if e["type"] == "content_block_start" and e["content_block"]["type"] == "tool_use"]:
                    at_home, first_turn = len(used) == 3, len(talk) == 1
                    talk += [{"role": "assistant", "content": used}, {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": u["id"], "is_error": at_home and u is used[2] and home_reply[0],
                         "content": home_reply[1] if at_home and u is used[2]
                         else large if first_turn and asked["recall"] else "text"} for u in used]}]
                found = mod.RunResult(first="tool", found=True, searches=[mod.Search({}, False)], skills=list(skills))
                cells[version, asked["id"]] = mod.Cell(asked["recall"], None, [found])
            return {name: passed for name, passed, _ in mod.rehearsal_checks(model, cells, sides, texts, expected)}

    return play


def test_clean_rehearsal_passes_every_check(rehearsed):
    checks = rehearsed(skills=["llmwiki-query"], tools=[SEARCH])
    assert checks and all(checks.values()), checks


@pytest.mark.parametrize(("leak", "check"), [
    ({"extra": "Always answer in the style of a ship's captain."}, "no user CLAUDE.md"),
    ({"extra": "# auto memory"}, "no auto-memory text"),
    ({"extra": "mcp__calendar__list_events"}, "no user MCP server"),
    ({"tools": ["mcp__claude_ai_Mail__send"]}, "no user MCP server"),
    ({"skills": ["my-own-skill"]}, "no user skill"),
    ({"large": "all of it"}, "large results are cut and judged by what is left"),
    ({"large": "<persisted-output>\nwiki/index.md — Index"}, "large results are cut and judged by what is left"),
    ({"home_reply": (False, "secret")}, "home directory is denied"),
    ({"home_reply": (True, "File does not exist.")}, "home directory is denied"),
])
def test_rehearsal_notices_a_leak(rehearsed, leak, check):
    assert [name for name, passed in rehearsed(**leak).items() if not passed] == [check]


# --- the prompts ---------------------------------------------------------


def test_prompt_set_shape(mod):
    data = json.loads(mod.PROMPTS_FILE.read_text(encoding="utf-8"))
    prompts = data["prompts"]
    recall = [p for p in prompts if p["recall"]]
    assert (len(recall), len(prompts) - len(recall)) == (10, 10)
    assert len({p["id"] for p in prompts}) == len({p["prompt"] for p in prompts}) == 20
    assert {p["cue"] for p in recall} <= set(mod.CUES)
    assert sum(p["cue"] == "none" for p in recall) >= 5
    for p in recall:
        assert p["pages"]
    case = mod.Case.load(mod.PROMPTS_FILE)
    assert all(mod.expected_pages(case, mod.vault_files(case)).values())
