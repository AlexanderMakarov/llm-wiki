# Cursor Agent CLI adapter

**Status:** Production
**Module:** `llmwiki.adapters.contrib.cursor_cli`
**Source:** [`llmwiki/adapters/contrib/cursor_cli.py`](../../llmwiki/adapters/contrib/cursor_cli.py)

This is **not** the Cursor IDE adapter. IDE Composer history uses [`cursor_ide`](cursor-ide.md) (global `state.vscdb`).

## What it reads

Cursor Agent CLI (`cursor-agent`) stores each chat under:

```
~/.cursor/chats/<workspace-hash>/<chat-uuid>/store.db
```

`store.db` is a content-addressed blob store. The adapter reconstructs conversation order from the root tree blob and keeps user prompts verbatim; system / tool-result noise is dropped for the wiki.

Store meta ``agentId`` becomes frontmatter ``sessionId`` (and a short ``slug``) — never the filesystem stem ``store``. Meta ``createdAt`` (unix ms) becomes the session ``timestamp`` / ``started`` date used in raw filenames.

## Enable it

Runs on bare `llmwiki sync` when `~/.cursor/chats/` exists. Override roots in `adapters.cursor_cli` or run `llmwiki configure-sources`.

```bash
python3 -m llmwiki sync                    # includes cursor_cli when store present
python3 -m llmwiki sync --adapter cursor_cli   # this source only
```

During sync, Cursor CLI token coverage reuses the parsed hook log and usage caches across conversations. Sync reloads changed files, so newly available usage is picked up on subsequent runs.

## Automated (headless) sessions

With `filters.exclude_headless` (default **true**), sync skips nested agents and the `-p` jobs it can recognise. The first matching rule on the store meta decides:

1. `subagentInfo` is present: skipped. This is a nested Task / subagent run.
2. `lastUsedModel` is set: imported. Cursor writes it only when you submit a prompt in the interactive UI, so interactive chats import in every approval mode, including `auto-review`.
3. `approvalMode` is `auto-review`, or `mode` is `search` (`--mode ask`): skipped. Without `lastUsedModel` this is a `-p` job.
4. None of these: imported. Some older stores record no launch details, and neither does a `-p` job run in another mode, so sync cannot tell them apart from chats.

Nested agents are controlled by **`exclude_headless`**, not by `include_subagents`. Set `"exclude_headless": false` to import everything.

If an earlier version skipped your interactive `auto-review` chats, a plain `sync` still treats them as unchanged. Release and import them once:

```bash
llmwiki migrate cursor-auto-review --vault /path/to/vault
llmwiki sync --adapter cursor_cli --vault /path/to/vault
```

See [`migrate cursor-auto-review`](../reference/cli.md#cursor-auto-review--import-skipped-interactive-cursor-cli-chats-486).

See [Multi-agent setup — What “automated” means](../multi-agent-setup.md#what-automated-headless-means).

## Configuration

```json
{
  "adapters": {
    "cursor_cli": {
      "roots": ["~/.cursor/chats"]
    }
  }
}
```

## See also

- [Cursor IDE adapter](cursor-ide.md)
- [Multi-agent setup](../multi-agent-setup.md)
- [`llmwiki/adapters/contrib/cursor_cli.py`](../../llmwiki/adapters/contrib/cursor_cli.py)
