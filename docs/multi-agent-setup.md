# Multi-Agent Setup

llmwiki reads sessions from multiple coding agents. Every shipped source is configured under `adapters.<name>` in `config.json`. Bare `llmwiki sync` runs all enabled coding-agent sources when their store is present; notes intake (Obsidian, ChatGPT export) needs `enabled: true`. Run `llmwiki configure-sources` after install to probe stores and write settings, or use `--adapter <name>` for a one-off limit.

## Which agents are supported

| Agent | Registry name | Session store | How to enable | Status |
|---|---|---|---|---|
| Claude Code | `claude_code` | `~/.claude/projects/` | Auto when store present (`adapters.claude_code`) | Production |
| Codex CLI | `codex_cli` | `~/.codex/sessions/` (and `~/.codex/projects/`) | Auto when store present | Production |
| Cursor Agent CLI | `cursor_cli` | `~/.cursor/chats/` | Auto when store present | Production |
| Cursor IDE | `cursor_ide` | `globalStorage/state.vscdb` (Composer) | bare sync after `configure-sources` Enable (or `--adapter cursor_ide`) | Production |
| OpenClaw | `openclaw` | `~/.openclaw/agents/` or `<vault>/.openclaw-sessions-inbox` | Auto when store present; set `adapters.openclaw.roots` for vault inbox | Production |
| OpenCode | `opencode` | OpenCode / OpenClaw app-config sessions dirs | Auto when store present | Production |
| GitHub Copilot Chat | `copilot_chat` | VS Code workspaceStorage | Auto when store present | Production |
| GitHub Copilot CLI | `copilot_cli` | `~/.copilot/session-state/` | Auto when store present | Production |
| Gemini (Antigravity CLI, Gemini CLI) | `gemini_cli` | `~/.gemini/` | Auto when store present | Production |
| ChatGPT export | `chatgpt` | `conversations.json` export | `enabled: true` + `export_dirs` (opt-in) | Production (export ingest) |
| Obsidian | `obsidian` | Configurable vault paths | `enabled: true` + `vault_paths` (opt-in notes intake) | Production |

Per-adapter detail: [Claude Code](adapters/claude-code.md) · [Codex CLI](adapters/codex-cli.md) · [Cursor Agent CLI](adapters/cursor-cli.md) · [Cursor IDE](adapters/cursor-ide.md) · [OpenClaw](adapters/openclaw.md) · [OpenCode](adapters/opencode.md) · [Copilot](adapters/copilot.md) · [Gemini](adapters/gemini-cli.md) · [ChatGPT](adapters/chatgpt.md) · [Obsidian](adapters/obsidian.md).

### Cursor Agent CLI vs Cursor IDE

- **Cursor Agent CLI** (`cursor_cli`) — working session source for Agent CLI chats under `~/.cursor/chats/`.
- **Cursor IDE** (`cursor_ide`) — working Composer ingest from global `state.vscdb` (alias `cursor` still resolves). Both adapters use the same `cursor-<12-char-hash>` project-id form when a workspace hash is known.

## What “automated” (headless) means

`filters.exclude_headless` defaults to **true**. It applies at **ingest** (`sync` never converts those sessions) and at **synthesis** / `--estimate` (already-converted raw files marked headless are skipped and not counted as backlog). Set `"exclude_headless": false` in `config.json` to keep automated launches.

| Source | Counts as automated (skipped when filter is on) |
|---|---|
| Claude Code | `entrypoint` starts with `sdk-` (e.g. `sdk-cli`) **or** `promptSource` is `sdk` — headless `claude -p` / Agent SDK runs |
| Cursor Agent CLI | Store meta has `subagentInfo` (nested agents), **or** has no `lastUsedModel` and either `approvalMode` is `auto-review` or `mode` is `search` (`-p` jobs). Interactive chats stay eligible in every approval mode, and so do stores with none of these fields. Nested Task/subagent runs are classified under `exclude_headless` (not `include_subagents`) |
| Cursor IDE | `composerHeaders.isSubagent` — agents spawned from a parent Composer stay skipped; user-facing Composer chats stay eligible |
| Codex CLI, OpenCode, Copilot CLI, Copilot Chat | No verified automation markers in the store yet — sessions are treated as **not** headless |
| OpenClaw | **All** OpenClaw sessions are treated as not headless |
| Gemini: Antigravity CLI | `agy -p` runs, and sub-agents they start: the conversation summary has `non_top_level` set and no parent |
| Gemini: Gemini CLI | **No marker** — `gemini -p` saves the same file as an interactive session, so scripted runs are imported |
| ChatGPT export, Obsidian | **Not applicable** — export / notes intake, not agent launches |

Legacy raw files with no `is_headless` marker stay eligible until you re-sync (re-convert) them. Sync still reports skipped automated sessions as one aggregate headless count in the filter summary.

## How default sync chooses adapters

1. Loads every shipped adapter from the registry.
2. For each adapter, checks whether its store path exists (`present`) and whether it is **enabled** for the next bare sync (yes/no). Cursor IDE is production and is selected on bare sync when Enabled in `configure-sources` (or auto when the store is present and not explicitly off) — set a lookback first so a large Composer DB stays bounded.
3. Includes every **coding-agent** source that is present, ingest-ready, and not explicitly disabled (`enabled: false` in `adapters.<name>`). Notes/export intake (Obsidian, ChatGPT) requires `enabled: true`.

```bash
# All enabled coding-agent sources with stores on disk
python3 -m llmwiki sync

# Limit to specific sources this run
python3 -m llmwiki sync --adapter cursor_cli openclaw
```

Run `llmwiki configure-sources` after install to probe paths (including `<vault>/.openclaw-sessions-inbox` when `vault.default_path` is set) and write `config.json`. The interview asks shared start date first (default today−30), then per source **Sessions · Earliest · In last 30 days** before Enable. Unset `filters.since` (skip the interview) still means unlimited. See [configuration-reference.md — Sync lookback](configuration-reference.md#sync-lookback).

## Checking detected agents

```bash
python3 -m llmwiki adapters
llmwiki adapters --wide
```

## Per-agent setup

### Claude Code

Sessions live at `~/.claude/projects/<project-dir-slug>/<session-uuid>.jsonl`. Sub-agent runs are under `subagents/agent-*.jsonl`. No configuration needed for a default sync.

### Codex CLI

Sessions under `~/.codex/sessions/` (date-bucketed) and optionally `~/.codex/projects/`. The adapter reads `session_meta.cwd` for the project slug and normalizes Codex JSONL into the shared format. Core adapter — production.

### Cursor Agent CLI

Runs on bare `sync` when `~/.cursor/chats/` exists. See [Cursor Agent CLI adapter](adapters/cursor-cli.md).

### Cursor IDE

```bash
python3 -m llmwiki sync --adapter cursor
```

Composer threads from global `state.vscdb`; spawned subagents skipped under default `exclude_headless`. Enable via `configure-sources` for bare sync (or `--adapter cursor_ide`). See [Cursor IDE adapter](adapters/cursor-ide.md).

### OpenClaw

Runs on bare `sync` when configured roots exist. Default native store: `~/.openclaw/agents/`. Vault mirror: `<vault>/.openclaw-sessions-inbox/<agent>/*.jsonl`. See [OpenClaw adapter](adapters/openclaw.md).

### OpenCode

Runs on bare `sync` when its store paths exist.

### GitHub Copilot Chat / CLI

Runs on bare `sync` when stores exist.

```bash
python3 -m llmwiki sync --adapter copilot_chat   # optional one-run limit
```

Copilot CLI: set `COPILOT_HOME` to override `~/.copilot`.

### Gemini (Antigravity CLI and Gemini CLI)

Antigravity CLI (`agy`) is the successor to Gemini CLI. Both keep conversations under `~/.gemini/`, so one adapter reads both. Runs on bare `sync` when that folder exists.

To use the wiki from inside Antigravity CLI:

```bash
llmwiki install-agent-kit --dest ~/.gemini/config --commands-as-skills
agy mcp add llmwiki -- python3 -m llmwiki.mcp
```

The first command adds the skills and every `/wiki-*` command. The second connects the wiki search tools. See [Gemini adapter](adapters/gemini-cli.md).

### ChatGPT / Obsidian

Export and notes intake. Set `enabled: true` (and paths) in config; they are outside automated-launch detection.

## Per-adapter configuration

Override roots in `config.json`:

```json
{
  "adapters": {
    "codex_cli": {
      "roots": ["~/custom/codex/sessions"]
    },
    "cursor_cli": {
      "roots": ["~/.cursor/chats"]
    },
    "openclaw": {
      "roots": ["~/.openclaw/agents", "<vault>/.openclaw-sessions-inbox"]
    },
    "obsidian": {
      "vault_paths": ["~/Documents/My Vault"],
      "exclude_folders": [".obsidian", "Templates"],
      "min_content_chars": 50
    }
  }
}
```

## Tips

1. Use `--adapter` to limit sync to one or more sources for a single run.
2. Each agent gets its own project slug from its store layout — sessions do not collide across agents.
3. The wiki layer is agent-agnostic once files are in `raw/`.
4. Schedule with `llmwiki install-automation` (or cron / Task Scheduler) rather than a hand-rolled loop.
5. Combine with `.llmwikiignore` to skip noisy projects from any adapter.
