# Gemini adapter (Antigravity CLI and Gemini CLI)

**Status:** Production
**Module:** `llmwiki.adapters.contrib.gemini_cli`
**Source:** [`llmwiki/adapters/contrib/gemini_cli.py`](../../llmwiki/adapters/contrib/gemini_cli.py)

Antigravity CLI (`agy`) is the successor to Gemini CLI (`gemini`). Both keep conversations under `~/.gemini/`, so llmwiki treats them as one agent, shown as Gemini.

Tested on Linux with Antigravity CLI 1.6.5 and Gemini CLI 0.74.1. macOS and Windows use the same `.gemini` folder in the home directory but were not tested.

## What it reads

| Tool | Path under `~/.gemini/` |
|---|---|
| Antigravity CLI | `antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl` |
| Gemini CLI | `tmp/<project>/chats/session-*.jsonl`, and `session-*.json` from older releases |
| Gemini CLI sub-agents | `tmp/<project>/chats/<parent-id>/*.jsonl` |

Prompt history, partial transcripts, and settings are ignored. When Gemini CLI has rewritten an old `.json` conversation as `.jsonl`, only the `.jsonl` is read. Conversations from the Antigravity desktop app and editor are not read.

If `GEMINI_CLI_HOME` is set, `$GEMINI_CLI_HOME/.gemini` is read too.

## Project, title, and sub-agents

| | Antigravity CLI | Gemini CLI |
|---|---|---|
| Project | Workspace folder name from `conversation_summaries.db` | Folder name from `.project_root` |
| Description | Conversation title from the same database | `summary` in the conversation file |
| Sub-agent | The database names a parent conversation | The file sits in the parent's folder |

`conversation_summaries.db` is opened read-only. If it cannot be read, Antigravity CLI conversations still import, under the project `antigravity-cli` and without a title.

A title saved after the page was written does not update the page until the conversation changes again.

## Automated (headless) sessions

- **Antigravity CLI:** `agy -p` runs are marked, and so are the sub-agents they start. `filters.exclude_headless` (default **true**) skips them.
- **Gemini CLI:** no marker. `gemini -p` saves the same file as an interactive session, so scripted runs are imported.

See [Multi-agent setup — What “automated” means](../multi-agent-setup.md#what-automated-headless-means).

## Tokens

Both tools record measured tokens for each reply.

| llmwiki | Antigravity CLI | Gemini CLI |
|---|---|---|
| Input | `input_tokens` | `input` − `cached` + `tool` |
| Cache read | `cache_read_tokens` | `cached` |
| Output | `output_tokens`, which includes thinking | `output` + `thoughts` |

Each reply counts once. Replies you rewound in Gemini CLI leave the page but still count, because they were used. A conversation without recorded tokens shows no figure.

The first `sync` imports every conversation still on disk, with its tokens. `llmwiki migrate session-tokens --adapter gemini_cli` recounts pages whose original file still exists.

## Use the wiki from Antigravity CLI

```bash
llmwiki install-agent-kit --dest ~/.gemini/config --commands-as-skills
agy mcp add llmwiki -- python3 -m llmwiki.mcp
```

- Antigravity CLI offers each skill as a slash command, so `/wiki-query`, `/wiki-sync`, and the rest appear after you type `/wiki-`.
- `python3` must be the interpreter that has llmwiki installed. Check the connection with `/mcp` inside `agy`.
- In `agy -p` runs, MCP tools need an allow rule such as `mcp(llmwiki/wiki_search)` under `permissions.allow`.
- Antigravity CLI reads `AGENTS.md` and `GEMINI.md`. Gemini CLI reads `GEMINI.md`.

In Gemini CLI, `gemini mcp add --scope user llmwiki python3 -- -m llmwiki.mcp` registers the server. Its custom commands use a different file format, so `/wiki-*` commands are not available there.

## Configuration

A root is a `.gemini` folder, not a folder inside it.

```json
{
  "adapters": {
    "gemini_cli": {
      "roots": ["~/.gemini"]
    }
  }
}
```

## Test it

```bash
python3 -m llmwiki adapters
python3 -m llmwiki sync --adapter gemini_cli
```

Synthetic examples of both formats are in [`tests/fixtures/gemini_cli/`](../../tests/fixtures/gemini_cli/).
