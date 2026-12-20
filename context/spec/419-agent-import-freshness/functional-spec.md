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

### 2.2 Import freshness in the Home "Pipeline state" table

- Each agent row of the Home "Pipeline state" table shows, under its agent badge, the agent's **last import age** (e.g. "imported 2 hrs ago").
- An agent whose last sync had import errors reads **stale** in red, with the word "stale" (not colour alone) and how far its newest conversation is ahead of its last import (e.g. "stale · lag 9 days").
- An agent whose store could not be read at all reads "error: can't read store" in red.
- Ages are relative to the moment the page is viewed, so an agent that stops importing ages visibly without a rebuild.
- Cursor IDE and Cursor CLI are separate agents everywhere on the site (badges, analytics, the table), so each has its own row and freshness.
- An agent with no imported conversation has no table row; its failures still show in the problems banner (§2.1, §2.4).
- The line shows only ages and status words — no file paths, usernames, or conversation titles.
- A row never reads "never imported": its sessions were imported. An agent the sync skips says why with a suffix on its import line: "imported 65 days ago; disabled" (for example Cursor IDE when its import is disabled) or "; no store" when its store is not on this machine. An agent no sync has recorded yet reads "no sync record yet". A wiki that has never synced (a demo, a site built on a machine without agents) shows nothing extra.
- The first sync with this feature takes an agent's last import time from what sync already processed, so agents with older imports do not start as "never".
  - **Acceptance Criteria:**
    - [ ] Given OpenClaw's last sync left an unreadable conversation, when the operator opens Home, then the OpenClaw row reads "stale" with its lag, and healthy agents show only their last-import age.
    - [ ] Given that state, when the operator fixes the cause and runs a sync for OpenClaw only, then the OpenClaw row no longer reads "stale".
    - [ ] Given an agent that imported last 3 days ago and nothing since, when the operator opens Home, then its row reads "imported 3 days ago".
    - [ ] Given Cursor IDE and Cursor CLI conversations, when Home is opened, then they are two rows with their own freshness.
    - [ ] The table never shows an absolute path in the freshness line.

### 2.3 Sync status report

- The existing sync status report gains an "Agent imports" section with one row per agent that sync would process on this machine, showing: agent name; status (ok, pending, STALE, ERROR, or never); last import age; newest conversation age; how many finished conversations appeared since the last sync and wait for the next one (pending); how many failed in the last sync; and the lag for stale agents.
- Status words are plain text ("STALE"), so they read correctly when output goes to a file.
- Conversations still in progress and conversations outside the agent's lookback window are not counted as pending.
- Existing counters, quarantine summary, and recent-activity lines stay.
  - **Acceptance Criteria:**
    - [ ] Given OpenClaw has a newer inbox conversation that the last sync could not read, when the operator runs the sync status report, then the OpenClaw row reads STALE and states the lag.
    - [ ] Given a new finished conversation that appeared after the last sync, when the operator runs the sync status report, then that agent shows "pending" with a count of 1.
    - [ ] After a successful sync for OpenClaw only, the sync status report shows OpenClaw as ok.
    - [ ] The section never prints absolute paths.

### 2.4 Unreadable agent stores are errors on Home

- When sync cannot list an agent's conversations at all (store missing permissions, locked or corrupt database, an importer crash), that agent fails, the other agents still sync, and:
  - the Home problems banner shows a Sync problem naming the agent with "could not list sessions" and the error;
  - the agent's Pipeline state row reads "error: can't read store";
  - the sync status report shows the agent as ERROR.
- The next sync that lists the store clears the error by itself.
  - **Acceptance Criteria:**
    - [ ] Given one agent's store raises an error while listing, when sync runs, then the other agents still import, and the Home banner names the failing agent with its error.
    - [ ] Given that error is fixed, when sync runs again, then the banner entry and the row's error disappear.

---

## 3. Scope and Boundaries

### In-Scope

- Treating unreadable new conversations as import errors (quarantine + Home Sync problem + error count).
- Per-agent last import, newest conversation, failure count, and lag, recorded by each sync.
- Per-agent freshness in the Home Pipeline state table, computed when the page is viewed from what the last sync recorded.
- Store-level listing failures reported as Sync problems on Home, with the other agents still syncing.
- Splitting the Cursor label into Cursor IDE and Cursor CLI site-wide.
- The "Agent imports" section in the sync status report, including the pending count.
- Docs and changelog.

### Out-of-Scope

- Per-agent notifications, e-mails, or a "quiet for N days" alarm; the operator reads last-import age directly.
- Per-agent scheduled timers or services outside the wiki tool.
- Detecting an agent that stopped writing conversations, or whose store moved (nothing new to import looks the same as a quiet agent); the growing last-import age is the signal.
- Showing on Home the conversations that appeared since the last sync (pending); that needs a store scan and stays in the status report.
- Automatic repair or re-import of failed conversations.
- Counting, in the status report's pending number, a conversation that was still in progress at the last sync and has finished since. It is intended: the next sync imports it, and pending counts only conversations that appeared after the last sync.
- Freshness of documents added by hand.
- Other roadmap items, including projects index ranking (#129) and project aggregation (#126).
