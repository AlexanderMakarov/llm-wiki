# Functional Specification: Contradictions — honest, non-blocking (v2.5.0)

- **Roadmap Item:** GitHub issue #452 — v2.5.0 part. The full design (meaning-based detection across sources and inside documents, relationships between claims, a review page, notes on wrong claims, migration) moves to #454.
- **Status:** Completed
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

Every source page carries a "Contradictions" section. It is the wiki's promise that a conflicting claim is never silently overwritten. Today the section is mostly filler: summarizing cannot see what other pages claim, so it writes "None identified." in hundreds of different wordings. The health check then guesses from wording whether each section is filler or a real conflict. That guessing has needed five fixes, still misfires, and fails the strict release check for v2.5.0. The unreleased document summarizer also started mixing a document's self-contradictions into the same section.

Desired outcome: for v2.5.0 the section honestly says that no cross-wiki check ran, the health check stops guessing and never fails a run because of contradictions, and the unreleased self-contradiction behaviour is withdrawn.

Success: the v2.5.0 demo passes the strict release check without hiding any recorded conflict.

---

## 2. Functional Requirements (The "What")

- **R1. Every newly summarized source page has a Contradictions section with an honest result.** This applies to session and document pages alike. When nothing is recorded, the section contains exactly one fixed sentence saying the source was not checked against existing wiki content. Otherwise it lists the recorded conflicts, keeping both claims visible.
  - **Acceptance Criteria:**
    - [x] Given a new session is summarized and the summary records no conflict, when the user opens its source page, then the Contradictions section shows only the fixed "not checked" sentence.
    - [x] Given a new document is summarized and records no conflict, when the user opens its source page, then the Contradictions section shows the same fixed sentence.
    - [x] Given a summary records a conflict with another page, when the user opens the source page, then the Contradictions section lists both claims and links the other page.

- **R2. No self-contradiction behaviour in v2.5.0.** Document summaries do not look for places where a document contradicts itself. No "(internal)" notes appear, and no separate self-contradiction section exists.
  - **Acceptance Criteria:**
    - [x] Given a document that says two incompatible things in different places, when it is summarized, then its source page has no "(internal)" notes and no self-contradiction section.

- **R3. The health check reports, never fails, and never guesses.** The health check no longer judges from wording whether a section is filler. A page whose section is missing, or holds anything other than the fixed sentence, is reported as an informational note naming the page. Informational notes never fail a run, including the strict mode used by the release check and automated daily runs.
  - **Acceptance Criteria:**
    - [x] Given a vault where some pages record conflicts and some lack the section, when the user runs the health check in strict mode, then the run succeeds and each such page is listed as informational.
    - [x] Given a page whose section holds only the fixed sentence, when the user runs the health check, then that page is not listed.
    - [x] Given the v2.5.0 demo vault, when the release check runs, then it passes, and no recorded conflict is removed or hidden to make it pass.

- **R4. Existing vaults keep working without migration.** Old pages (filler wording, or no section) are not rewritten. They only appear as informational notes.
  - **Acceptance Criteria:**
    - [x] Given a vault created with v2.4.0, when the user upgrades and runs the health check, then no new warnings or errors about contradictions appear.

- **R5. Guidance matches behaviour.** The agent commands for ingest, sync, update, reflect and lint, the user docs, and the wiki's hard rule describe the section the same way: always present, a fixed "not checked" sentence when empty, both claims kept when a conflict is recorded, informational in the health check.
  - **Acceptance Criteria:**
    - [x] Given a user reads the health-check docs or the agent's lint guidance, when they look up contradictions, then they see it described as informational with the fixed sentence, not as a filler-detecting warning.

---

## 3. Scope and Boundaries

### In-Scope

- The fixed "not checked" sentence for new session and document summaries.
- Removing self-contradiction instructions from the unreleased document summarizer.
- The health check reporting contradictions as informational, without guessing from wording.
- Docs, agent-command guidance, and the wiki's hard rule updated to match.
- Follow-up issue #454 captures the full design.

### Out-of-Scope

All of the following go to #454:

- Meaning-based detection of conflicts between a new source and existing wiki content, including batching to keep tokens and wall time low. Measured on a ~1.9k-source vault: one call per touched topic is about 23 extra calls a day, versus one batched call per run.
- Self-contradictions inside one document, designed together with the above.
- Relationships between claims ("A confirms B", "A contradicts B", "both true in different contexts") with a description.
- A review page for open contradictions (like Candidates), and notes marking a claim as wrong once a contradiction is resolved, while raw stays immutable.
- Migrating existing pages (filler wording, missing sections), and switching "not checked" to "none found" once detection is real.
