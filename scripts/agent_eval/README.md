# Agent eval: does the agent use our skill and MCP tools?

Compares two versions of a skill and its MCP tool descriptions: the package at a git ref (old) and the working tree (new). It runs the same prompts through headless Claude Code and reports, as percentages of runs:

- **Looked:** the agent called the skill, the search tool, or the page tool, or opened a vault file.
- **Found:** a search returned, or the agent opened, a page that answers the prompt.
- **Search words:** what it searched for, per prompt and run.

It runs only when you start it. It is not in CI or the wheel.

## Use

```bash
python3 scripts/agent_eval/run.py --rehearse --runs 1    # free, do this first
python3 scripts/agent_eval/run.py --runs 1               # small paid run
python3 scripts/agent_eval/run.py --save NAME            # full paid run, saved
```

`--rehearse` runs the real CLI against a local stand-in model (`stand_in_model.py`). It proves the wiring and the isolation, not the wording. `--help` lists the other options.

`--save NAME` adds one row per run to [`results.csv`](results.csv). A name can be used once per case. Read the new rows before you commit them.

Finish wording edits before you start: the package is copied once, at the start.

## Results

An empty cell in `results.csv` means unknown or not applicable.

| Column | Meaning |
|---|---|
| `test`, `case`, `partial` | Name given to `--save`, case file, and whether the token limit stopped the test. |
| `version`, `ref` | `old` or `new`, and its commit. `+dirty` means uncommitted changes. A commit can disappear when a branch is squashed. |
| `prompt`, `group`, `cue`, `run` | Prompt id, `recall` or `near-miss`, its cue, and the repeat. |
| `looked`, `first` | Whether the agent looked, and what came first: `skill`, `tool`, or `file`. |
| `searches` | Search words, split by a vertical bar. `*` marks a search that returned an expected page. A blank call shows its JSON input. |
| `found`, `found_first_search` | For recall runs that looked. Blank calls do not count as the first search. |
| `blank_searches` | Search calls that named nothing to search for. |
| `ended`, `error` | Why the run ended. |
| `*_tokens`, `cost_usd` | See [Tokens and cost](#tokens-and-cost). |

Saved tests:

- `recall-full`: the full comparison for [#394](https://github.com/AlexanderMakarov/llm-wiki/issues/394). Use this one.
- `recall-first-pass`: one run per prompt. Agents were stopped after three other tool calls, now eight, so do not compare it with later tests.
- `blank-check-*`: a one-off check of blank search calls with the new wording, not made by `run.py`. Tools were deferred, preloaded, or the prompt asked for a search directly (`direct`).

Tokens were not saved for the first two.

## Add prompts or a case

Edit `prompts/recall.json`, or copy it and pass `--prompts FILE`.

| Key | Meaning |
|---|---|
| `skill`, `server`, `search_tool`, `page_tool` | What is under test. The skill must be in `llmwiki/agent_kit/skills/`, the tools in the llmwiki MCP server. |
| `project_files` | Contents of the temporary project. |
| `vault` | Vault folder in this repository. The case uses [`demo`](../../demo/README.md). |
| `prompts[].recall` | `true` if the agent should look, `false` for a near-miss. |
| `prompts[].cue` | For recall prompts: `past` mentions earlier work, `none` gives no hint, `named` names llmwiki. |
| `prompts[].pages` | For recall prompts: patterns for the vault pages that answer it, such as `wiki/sources/app/*-totals.md`. `*` covers the date, which changes with each demo refresh. Any one page counts as found. |

A pattern that matches no page stops the test before any run. Read [Privacy of committed cases](#privacy-of-committed-cases) first.

## Isolation

- The agent works in a temporary project with one skill, one MCP server, and a temporary copy of the case's vault. Only `wiki/` and `raw/` files tracked by git are copied, and both versions get the same copy. Your real vault and its config are never read.
- User settings, plugins, skills, MCP servers, `CLAUDE.md`, and auto-memory are not loaded. `--rehearse` checks this in the captured requests.
- Reading the home directory is denied. Shell, edit, web, and sub-agent tools are off.
- A run with a foreign plugin or MCP server, a timeout, or a failure is an error. Errors are listed and left out of the percentages.

## Tokens and cost

The script counts tokens and keeps no prices. `cost_usd` is what Claude Code itself reports at the end of a run. A run that is stopped early reports neither its cost nor its output tokens, so both stay empty.

No run starts once `--max-tokens` are used, cached tokens included (default 10 million; a full test uses about 60,000 per run). Claude Code also stops a single run at $0.20. The first run of each prompt finishes before its repeats start, so the repeats read the prompt cache. On 2026-12-28 a Sonnet run cost a few cents.

## Limits

- Claude Code cuts a very large search result to a short preview or an error. A page counts as found only if the part the model received lists it. Outside the test an agent can open the saved full result; here that is denied, because the file is in the home directory.
- A clean project has no competing skills and no long history, so scores are higher than in real work. Compare old with new, not with real usage.
- "Found" means the page is somewhere in the results, not that it ranks first or was opened. The demo vault is small, so this says little about search quality in a large one.
- Twenty prompts show a large change, not a small one.
- Only Claude Code is driven.
- Runs stop once the outcome is clear, so the quality of the final answer is not measured.

## Privacy of committed cases

Cases and results are public, so anonymize prompts and project files before you commit. Keep out anything about a real machine, server, network, account, or person: names, companies, host names, service lists, paths, ports, installed tools, schedules. Changing names is not enough; leave such prompts out. To test recall, ask about the demo's invented projects. The automatic clean-up of results covers this machine's details, not what a prompt says.
