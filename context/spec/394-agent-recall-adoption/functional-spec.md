# Functional Specification: Agents recall past work without being told to

- **Roadmap Item:** GitHub issue [#394](https://github.com/AlexanderMakarov/llm-wiki/issues/394) — spike: why agents rarely use llmwiki MCP/skills (adoption, not just IR)
- **Status:** Completed, with exceptions noted in 2.2 and 2.4
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

The wiki pays off only when an agent looks in it. Today agents almost never look unless the user names it.

First measurements on one real machine, automated runs and work on llmwiki itself excluded:

- In 13% of interactive sessions the user's words suggested earlier work ("did we decide", "again", "remember"). The recall skill and the wiki tools were on offer in all of those. The agent looked in the wiki in 10% of them.
- The recall skill was never used, in any session.
- When agents do search, long phrases fail more: 35% of one-word searches found nothing, against 57% of longer ones.
- Of the session summaries and topic pages in the vault, 94% are session summaries and 6% are reviewed topic pages.

These figures come from simple word matching, so they show scale, not exact rates.

This work explains the cause, rewrites the existing recall skill, and tests whether the rewrite helps. Success means an agent looks in the wiki when a question depends on past work, and stays out of it when it does not.

---

## 2. Functional Requirements (The "What")

### 2.1 A written finding

- **As a** maintainer, **I want** one page that says why agents skip the wiki, **so that** I know what to fix next.
  - **Acceptance Criteria:**
    - [x] The page gives a verdict on each of the issue's six hypotheses: supported, not supported, or not settled, with the evidence.
    - [x] The page ranks four levers by expected effect: skill wording, tool descriptions, vault curation, and search quality.
    - [x] The page compares llmwiki's recall skill with the Memex one.
    - [x] The page explains why the existing skill was rewritten and no second skill was added.
    - [x] The page states how the numbers were obtained and their limits.
    - [x] The page gives percentages only, never raw counts from a real machine. It holds no project names, page titles, search text, or personal paths.

### 2.2 The rewritten recall skill

- **As a** user, **I want** my agent to check my past work when my question depends on it, **so that** I do not have to name the wiki.
  - **Acceptance Criteria:**
    - [ ] Given the skill is installed, when I ask about an earlier decision, fix, or preference without saying "wiki", then the agent searches the wiki before it answers. _Met in part: always when the question mentions the past, in half of the runs when it gives no hint._
    - [x] When I ask a general question or give a self-contained task, then the agent does not search the wiki.
    - [x] The agent searches through the wiki tools first and opens only the pages it needs. It reads vault files directly only when those tools are missing.
    - [x] When a phrase of several words finds nothing, the agent tries its most distinctive word once. When a single distinctive word finds nothing, the agent stops and says the wiki has nothing.
    - [ ] The answer names the pages it came from. When the wiki has nothing, the agent says so and does not invent an answer. _Met in part: the skill says so, but most agents use the search tool without loading the skill, and then often do not name the page._
    - [x] Looking something up changes nothing in my vault. The agent saves an answer only when I agree. Today the skill also adds a log line on every question.
    - [x] The `/wiki-query` command still works and still logs the question.
    - [x] I get the new version by re-running the usual install command. The skill keeps its name, so no duplicate is left behind.

### 2.3 A repeatable trigger test

- **As a** maintainer, **I want** a small test of when the skill fires, **so that** later wording changes are measured, not guessed.
  - **Acceptance Criteria:**
    - [x] The test has at least 10 questions that should lead to a wiki search and at least 10 that should not. The second group holds real requests, anonymized. The first keeps real phrasing but asks about the invented projects of the demo vault. At least half of the first group gives no hint that past work matters. At most one question in each group names the wiki.
    - [x] When I run one command, I see how often the old and new wording looked in the wiki, which words were searched, and whether the search found the right page.
    - [x] The new wording triggers a search on more of the first group than the old, and wrongly on at most 1 in 10 of the second. If it does not, the finding says so and names the next lever.
    - [x] The test runs only when a maintainer starts it, because it spends AI tokens. It never touches the real vault.

### 2.4 Follow-up work

- The finding leads to action.
  - **Acceptance Criteria:**
    - [ ] Each recommendation not delivered here points to an open issue: an existing one where it fits, otherwise a new one. _The new issue is filed after the merge request, at the user's request._

---

## 3. Scope and Boundaries

### In-Scope

- The finding, the skill rewrite, the trigger test, matching documentation, and follow-up issues.
- Small wording fixes to the search and read tool descriptions, if the evidence supports them.

### Out-of-Scope

- Hooks, automatic injection of wiki text, or any new text added to every session. The skill's short description, already loaded today, is the only such text, and it stays about the same length.
- Better search matching (issue [#392](https://github.com/AlexanderMakarov/llm-wiki/issues/392)) and shorter search results (issue [#390](https://github.com/AlexanderMakarov/llm-wiki/issues/390)).
- Renaming the wiki tools.
- Site search, a token crawler, and the sync, ingest, and full-pipeline skills.
