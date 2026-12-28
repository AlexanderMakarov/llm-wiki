# Agent eval: does the agent use our skill and MCP tools?

Compares two versions of a skill and its MCP tool descriptions: the package at a git ref (old) and the working tree (new). It runs the same prompts through headless Claude Code and reports, as percentages of runs:

- **Looked:** the agent called the skill, the search tool, or the page tool, or opened a vault file.
- **Found:** a search returned, or the agent opened, a page that answers the prompt.
- **Search words:** what it searched for, per prompt and run.

It runs only when you start it. It is not in CI or the wheel.

## Use

```bash
python3 scripts/agent_eval/run.py --rehearse --runs 1   # free, do this first
python3 scripts/agent_eval/run.py --runs 1 --max-usd 2  # small paid run
python3 scripts/agent_eval/run.py --save NAME           # full paid run, saved
```

`--rehearse` runs the real CLI against a local stand-in model (`stand_in_model.py`). It proves the wiring and the isolation, not the wording. `--help` lists the other options.

`--save NAME` writes `results/<UTC date>-NAME.json` and a readable `.md`. Paths, account names, host names, and session ids are removed. Read both files before you commit them. A run stopped by the budget is saved as partial. The commits named in a result can disappear when a branch is rebased or squashed; the compared texts are in the file.

Finish wording edits before you start: the package is copied once, at the start.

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

## Cost

On Sonnet the first run of a prompt costs about $0.04 and a repeat about $0.02, because the repeat reads the prompt cache. The script finishes the first run of each prompt before it starts the repeats. Runs that search several times cost more. Each run is capped at $0.20, and no run starts that could pass `--max-usd` (default 6). Prices are in a table in `run.py`; check it when a new model comes out.

## Limits

- Claude Code cuts a very large search result to a short preview or an error. A page counts as found only if the part the model received lists it. Outside the test an agent can open the saved full result; here that is denied, because the file is in the home directory.
- A clean project has no competing skills and no long history, so scores are higher than in real work. Compare old with new, not with real usage.
- "Found" means the page is somewhere in the results, not that it ranks first or was opened. The demo vault is small, so this says little about search quality in a large one.
- Twenty prompts show a large change, not a small one.
- Only Claude Code is driven.
- Runs stop once the outcome is clear, so the quality of the final answer is not measured.
- The spend of a stopped run comes from token counts and can read slightly low.

## Privacy of committed cases

Cases and results are public, so anonymize prompts and project files before you commit. Keep out anything about a real machine, server, network, account, or person: names, companies, host names, service lists, paths, ports, installed tools, schedules. Changing names is not enough; leave such prompts out. To test recall, ask about the demo's invented projects. The automatic clean-up of results covers this machine's details, not what a prompt says.
