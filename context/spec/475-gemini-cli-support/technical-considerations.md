# Technical Specification: Complete Gemini support (Antigravity CLI and Gemini CLI)

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

Extend the existing `gemini_cli` adapter to read both stores. The adapter id, config key, and `gemini-cli` tag stay, so no migration is needed. The reader-facing name becomes "Gemini".

The adapter hands the shared converter normal Claude-shaped records. `llmwiki/convert.py` needs no Gemini-specific code. The agent kit gains one install option for agents that take slash commands from skills.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### 2.1 Discovery — `llmwiki/adapters/contrib/gemini_cli.py`

| Store | Path under a root |
|---|---|
| Antigravity CLI | `antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl` |
| Gemini CLI | `tmp/<project>/chats/session-*.jsonl` and `session-*.json` |
| Gemini CLI sub-agents | `tmp/<project>/chats/<parent-id>/*.jsonl` |

- Globs are exact. `transcript.jsonl`, `chunks/`, `history.jsonl`, and `logs.json` never match.
- When a `.json` file has a `.jsonl` twin, only the `.jsonl` is used. Gemini CLI creates the twin when an old conversation is resumed.
- Default roots: `~/.gemini`, plus `$GEMINI_CLI_HOME/.gemini` when set. The XDG and AppData roots are removed: neither tool uses them.

### 2.2 Antigravity CLI records

| Native | Shared record |
|---|---|
| `USER_INPUT` | User prompt: the text inside `<USER_REQUEST>` only |
| `PLANNER_RESPONSE` | Assistant turn: text, tool calls, model, usage. `response_id` becomes `message.id` |
| `GENERIC` | Tool result, paired with pending calls in order. `ERROR` / `INVALID` mark it as an error |
| `SYSTEM_MESSAGE` | Dropped, except the opening one of a sub-agent, which is its prompt |

- Project folder, title, and parent come from `conversation_summaries.db`, opened read-only, one row per conversation.
- If the database or row is missing, the conversation still imports: project `antigravity-cli`, no title, not marked scripted.

### 2.3 Gemini CLI records

- The `.jsonl` file is an edit log. Replay it: messages upsert by `id`; apply `$set`, `$patch`, and `$rewindTo`. The older `.json` file is one document with `messages`.
- `user` and `gemini` messages map to turns. `toolCalls` carry their own results, so `functionResponse` user messages are dropped, as are `<session_context>` messages and `info` / `warning` / `error` notices.
- Project folder comes from `.project_root` beside `chats/`. Fallback: the `<project>` folder name, or `gemini-cli` when that is a 64-character hash.
- Title is the last `summary`.

### 2.4 Tokens (#329)

| Shared field | Antigravity CLI | Gemini CLI |
|---|---|---|
| `input_tokens` | `input_tokens` | `input` − `cached` + `tool` |
| `cache_read_input_tokens` | `cache_read_tokens` | `cached` |
| `output_tokens` | `output_tokens` (includes thinking) | `output` + `thoughts` |

- Every reply carries a message id, so `compute_token_totals` counts repeats once.
- A reply removed by `$rewindTo` or `$patch` leaves a usage-only record with no visible content.
- Missing usage stays missing. It is never written as zero.

### 2.5 Adapter hooks

- `normalize_records`: opens with an `init` record holding `sessionId`, `cwd`, and `slug` (first 8 characters of the id). Without the slug, every Antigravity page would be named after `transcript_full`.
- `is_headless_session`: true when the root conversation has `non_top_level=1` and no parent. A sub-agent of a scripted run counts as scripted. Always false for Gemini CLI.
- `is_subagent`: parent id set, or a file inside `chats/<parent-id>/`.
- `holds_no_conversation`: true for recognised files without a prompt or reply. Damaged files stay errors.

### 2.6 Agent kit — `llmwiki/install_agent_kit.py`

- New flag `--commands-as-skills`. Each `commands/<name>.md` installs as `skills/<name>/SKILL.md`, with `name` and `description` frontmatter; the description is the command's first line.
- The manifest records the choice, so a later plain re-run and the doctor heal keep it. Existing prune rules remove the old `commands/` copies.
- Antigravity CLI: `llmwiki install-agent-kit --dest ~/.gemini/config --commands-as-skills`.

### 2.7 Wiki use, UI, and docs

- `GEMINI.md`: one line, `@AGENTS.md`. Antigravity CLI reads `AGENTS.md` itself; Gemini CLI needs the import.
- MCP docs: `agy mcp add llmwiki -- python3 -m llmwiki.mcp`.
- Home: add an `agy -i "/wiki-candidates"` launcher beside the others.
- "Gemini" label and coverage text in `viz_tokens.py` and `render/js.py`.
- Update the docs named in the issue, plus `docs/reference/cli.md`, `docs/configuration-reference.md`, `docs/troubleshooting.md`, `docs/cheatsheet.md`, `docs/UPGRADING.md`, and `CHANGELOG.md`.

---

## 3. Impact and Risk Analysis

- **Private store format:** either tool can change its files. Unrecognised content is reported as a sync error, and the docs name the tested versions.
- **`non_top_level` is undocumented:** it matched 11 of 11 local conversations. If it disappears, scripted runs import; hands-on ones are not lost.
- **Late titles:** a title saved after the page was written does not refresh it, because the transcript file did not change. Documented.
- **Reading a live database:** read-only mode with a short timeout. A locked database falls back as if the row were missing.
- **Custom roots:** `adapters.gemini_cli.roots` must point at a `.gemini` folder. Noted in `UPGRADING.md`.

---

## 4. Testing Strategy

- Synthetic fixtures in `tests/fixtures/gemini_cli/` for both stores, with expected Markdown in `tests/snapshots/gemini_cli/`. The summaries database is built inside the test.
- Adapter tests: discovery, both formats, replay, tokens, titles, slugs, sub-agents, scripted runs, empty and damaged files. Extend existing test files where they cover the subject.
- Converter round trip through `sync` into a temporary vault, run twice to prove no duplicates.
- Kit tests: conversion, manifest memory, prune.
- Live check on Linux: sync the real `~/.gemini` into the throwaway vault, compare token sums with `agy`'s own report, then check Home and Analytics in a browser.
