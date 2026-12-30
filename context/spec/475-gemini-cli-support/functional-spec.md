# Functional Specification: Complete Gemini support (Antigravity CLI and Gemini CLI)

- **Roadmap Item:** GitHub issue #475 — complete end-to-end Gemini CLI support. Covers Gemini token capture from #329.
- **Status:** Completed
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

Google moved Gemini CLI users to its successor, Antigravity CLI (`agy`). Both keep conversations in the same home folder. The product lists Gemini CLI as supported, but conversations from neither tool import correctly. Readers get no Gemini pages, no Gemini token counts, and docs that disagree about whether it works.

The product treats both tools as one agent, shown as Gemini. Antigravity CLI is the primary target. Gemini CLI conversations import too, because older ones stay on disk and some paid users still run it.

Desired outcome: an Antigravity CLI or Gemini CLI user runs sync and sees their conversations next to those of every other agent, and can use the wiki from inside Antigravity CLI.

Success: a conversation held in either tool appears as a complete, correctly attributed page with its measured tokens, and the docs state what works.

---

## 2. Functional Requirements (The "What")

- **R1. Gemini conversations import as complete pages.** Each page shows the user's prompts, Gemini's replies, tool activity with results, the model, and the time. Antigravity CLI conversations import, and so do Gemini CLI conversations in its older and current saved forms. Background text that either tool adds by itself is not shown as a user prompt.
  - **Acceptance Criteria:**
    - [x] Given an Antigravity CLI conversation with a file read, when the user runs sync, then its page shows the prompt, the reply, the tool activity, and the model, each exactly once.
    - [x] Given one Antigravity CLI conversation and one Gemini CLI conversation in each saved form, when the user runs sync, then all three appear under the Gemini agent.
    - [x] Given a Gemini CLI conversation where the user went back and replaced a prompt, when the user runs sync, then the page shows only the final version.

- **R2. Conversations land under the right project, with a readable description.** The project is the folder the tool was working in. When the tool saved a title, the page uses it as the description. Helper-agent conversations are marked as such.
  - **Acceptance Criteria:**
    - [x] Given conversations held in two folders, when the user opens Projects, then each appears under its own folder's name.
    - [x] Given a conversation with a saved title, when the user opens its page, then the description is that title.
    - [x] Given a conversation run by a helper agent, when the user opens its page, then it is marked as a sub-agent conversation.

- **R3. Each conversation is picked up once, other files are ignored, and empty conversations are skipped quietly.** The tools keep prompt history, partial copies, and settings beside conversations. Those never become pages.
  - **Acceptance Criteria:**
    - [x] Given an Antigravity CLI home with two conversations, when the user runs sync, then exactly two Gemini pages appear and no errors are reported.
    - [x] Given a conversation opened and left before any prompt, when the user runs sync, then no page and no error appear.
    - [x] Given a damaged or unrecognised conversation file, when the user runs sync, then it is reported as an error.

- **R4. Measured Gemini tokens count toward Tokens.** Every model reply counts once. Cached input is not counted twice. Replies the user later undid still count, because they were used. Conversations without token data show no figure, never zero.
  - **Acceptance Criteria:**
    - [x] Given a conversation with recorded tokens, when the user opens the Tokens hint, then Gemini is listed with an amount equal to the sum the tool recorded.
    - [x] Given a conversation without recorded tokens, when the user opens its page, then no token figure is shown.

- **R5. Automated runs are skipped when the tool marks them, and documented when it does not.** Gemini CLI saves scripted and hands-on conversations identically, so both import. Antigravity CLI marks scripted runs, so they are skipped by default like those of other agents.
  - **Acceptance Criteria:**
    - [x] Given one scripted and one hands-on Antigravity CLI conversation, when the user runs sync with default settings, then only the hands-on one becomes a page.
    - [x] Given a reader checks the automated-run table in the docs, when they find Gemini, then it states the tested behaviour of each tool.

- **R6. The wiki is usable from inside Antigravity CLI.** The project instructions load. Installing the agent kit for it gives working skills, including each `/wiki-*` command. The docs give a tested way to connect the wiki search tools.
  - **Acceptance Criteria:**
    - [x] Given the kit is installed for Antigravity CLI, when the user types `/wiki-`, then the wiki commands are offered.
    - [x] Given the user followed the connection steps, when they list tool servers in Antigravity CLI, then the wiki server is listed and its search answers.
    - [x] Given pending candidates, when the user opens the review commands on Home, then an Antigravity CLI launcher is offered beside the existing ones.

- **R7. Every document tells the same story.** Status, saved-conversation location, supported releases, and known limits agree across the docs.
  - **Acceptance Criteria:**
    - [x] Given a reader compares the README, FAQ, multi-agent guide, feature matrix, and Gemini page, when they look up Gemini CLI, then all state the same status and no page links to a missing example.

---

## 3. Scope and Boundaries

### In-Scope

- Import, projects, titles, helper-agent marking, tokens, docs, and changelog for both tools. Wiki use from Antigravity CLI.
- Verification on Linux with real Antigravity CLI 1.6.5 and Gemini CLI 0.74.1. macOS and Windows locations are not tested live, and the docs say so.

### Out-of-Scope

- Conversations from the Antigravity desktop app and editor.
- `/wiki-*` commands inside the older Gemini CLI, which needs its own command format.
- Guessing token counts when none were recorded.
- Token support for other agents.
- Guessing which conversations were automated.
