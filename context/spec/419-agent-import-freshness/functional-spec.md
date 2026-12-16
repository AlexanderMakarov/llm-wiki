# Functional Specification: Per-agent import freshness and explicit unreadable-conversation errors

- **Roadmap Item:** [#422](https://github.com/AlexanderMakarov/llm-wiki/issues/422) — Show per-adapter ingest staleness in CLI and static site home
- **Status:** Approved
- **Author:** 4ellendger

---

## 1. Overview and Rationale (The "Why")

The wiki imports conversations from several coding agents (Claude Code, Cursor, Codex, OpenClaw, …). When one agent changes its storage format or its store gets out of sync, that agent's import can stop without anyone noticing. Two failures are silent today:

- **A format change that reads as empty.** New conversation files load, but nothing readable comes out. Sync files them under "filtered", the same bucket as sessions the operator excluded on purpose: no error, no Home warning.
- **An agent going quiet.** The only status shows one overall "last sync" time, so an agent that has imported nothing for two weeks looks as healthy as one that imported an hour ago.

Nobody runs the status command routinely; the operator looks at the published wiki's home page. So the home page is the primary surface, and import failures must be errors there, not quiet counters.

Success: a broken agent import shows on the home page — as a Sync problem and as a "stale" agent — after the first sync that hits it, and every agent's last-import age is visible at a glance.

---

## 2. Functional Requirements (The "What")

### 2.1 Unreadable new conversations are import errors

- When sync finds a new or changed conversation from an agent, reads it, and gets no readable conversation out of it, that conversation is an import error, exactly like a conversation that crashed the import:
  - it is listed in the quarantine with a reason saying no readable conversation was found and the agent's store format may have changed;
  - the Home problems banner shows a Sync problem naming the agent;
  - sync's summary counts it under errors.
- A conversation that becomes empty only because the operator's own filters removed every part of it stays a quiet skip, not an error.
- A truly empty file (zero bytes) stays a quiet skip.
- When a later sync reads the conversation successfully, the error clears by itself.
  - **Acceptance Criteria:**
    - [ ] Given a new finished conversation file in a format the agent's importer does not understand, when a full sync runs, then the Home problems banner shows a Sync problem naming that agent, and the quarantine lists the file with a "no readable conversation" reason.
    - [ ] Given a conversation whose every part is removed by the operator's configured filters, when sync runs, then no error or banner entry appears for it.
    - [ ] Given the unreadable conversation is later replaced by a readable one, when sync runs again, then the quarantine entry and the agent's stale mark disappear.

### 2.2 Home "Agent imports" strip

- The Home page shows a compact "Agent imports" line with one chip per agent that this wiki has synced from.
- Each chip shows the agent name and its **last import age** (e.g. "claude_code · imported 2h ago", "openclaw · never imported").
- An agent whose last sync attempt had import errors is marked **stale** with the word "stale" (not colour alone) and states how far its newest conversation is ahead of its last import (e.g. "openclaw · stale · imported 9d ago · lag 9d").
- Ages are relative to the moment the page is viewed, so an agent that stops importing ages visibly without a rebuild.
- The strip shows only agent names, ages, and counts — no file paths, usernames, or conversation titles.
- A wiki that has never synced from any agent (for example a demo or a site built on a machine without agents) shows no strip.
  - **Acceptance Criteria:**
    - [ ] Given OpenClaw's last sync left an unreadable conversation, when the operator opens Home, then the OpenClaw chip reads "stale" with its lag, and healthy agents show only their last-import age.
    - [ ] Given that state, when the operator fixes the cause and runs a sync for OpenClaw only, then the OpenClaw chip no longer reads "stale".
    - [ ] Given an agent that imported last 3 days ago and nothing since, when the operator opens Home, then its chip reads "imported 3d ago".
    - [ ] The Home page never shows an absolute path in the strip.
    - [ ] Given a wiki that has never synced from an agent, when Home is opened, then no "Agent imports" strip is shown and no error appears.

### 2.3 Sync status report

- The existing sync status report gains an "Agent imports" section with one row per agent that sync would process on this machine, showing: agent name; status (ok, pending, STALE, or never); last import age; newest conversation age; how many finished conversations appeared since the last sync and wait for the next one (pending); how many failed in the last sync; and the lag for stale agents.
- Status words are plain text ("STALE"), so they read correctly when output goes to a file.
- Conversations still in progress and conversations outside the agent's lookback window are not counted as pending.
- Existing counters, quarantine summary, and recent-activity lines stay.
  - **Acceptance Criteria:**
    - [ ] Given OpenClaw has a newer inbox conversation that the last sync could not read, when the operator runs the sync status report, then the OpenClaw row reads STALE and states the lag.
    - [ ] Given a new finished conversation that appeared after the last sync, when the operator runs the sync status report, then that agent shows "pending" with a count of 1.
    - [ ] After a successful sync for OpenClaw only, the sync status report shows OpenClaw as ok.
    - [ ] The section never prints absolute paths.

---

## 3. Scope and Boundaries

### In-Scope

- Treating unreadable new conversations as import errors (quarantine + Home Sync problem + error count).
- Per-agent last import, newest conversation, failure count, and lag, recorded by each sync.
- The Home "Agent imports" strip, computed when the page is viewed from what the last sync recorded.
- The "Agent imports" section in the sync status report, including the pending count.
- Docs and changelog.

### Out-of-Scope

- Per-agent notifications, e-mails, or a "quiet for N days" alarm; the operator reads last-import age directly.
- Per-agent scheduled timers or services outside the wiki tool.
- Detecting an agent that stopped writing conversations, or whose store moved (nothing new to import looks the same as a quiet agent); the growing last-import age is the signal.
- Showing on Home the conversations that appeared since the last sync (pending); that needs a store scan and stays in the status report.
- Automatic repair or re-import of failed conversations.
- Freshness of documents added by hand.
- Other roadmap items, including projects index ranking (#129) and project aggregation (#126).
