# Functional Specification: Every release page opens with a plain summary

- **Roadmap Item:** GitHub issue [#457](https://github.com/AlexanderMakarov/llm-wiki/issues/457) — open every GitHub Release with a user-facing summary. The issue proposed the changelog as the source; the maintainer chose the release tag's message
- **Status:** Completed. The first real release page is checked at the next release
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

A release page today shows only a generated list of merged changes. A reader has to decode dozens of titles to learn what the release is for and whether to upgrade. The 2.5.0 page got a readable summary only because someone wrote it by hand after publishing.

Every new release page should answer two questions first: what changed for me, and how do I upgrade.

Success: from the next release on, no release page needs hand-editing after it is published, and none is published without a summary.

---

## 2. Functional Requirements (The "What")

### 2.1 The release page opens with the summary

- **As a** user reading a release page, **I want** a short plain-words summary first, **so that** I know what the release gives me without reading the change list.
  - **Acceptance Criteria:**
    - [x] When I open a new release page, the first line is a bold lead with the version and the release's theme, followed by a 1–3 sentence summary. Example: "**llmwiki 2.5.0: self-healing installs.** `llmwiki doctor` diagnoses install and vault problems and repairs them with your consent. …"
    - [x] The theme and summary are the same text as in that version's release tag message: first line the theme, then the summary.
    - [x] After the summary comes an "Upgrading" line that links to the upgrade guide as it was at that release.
    - [x] After the upgrade line comes the generated "What's Changed" list, unchanged.

### 2.2 The maintainer writes and confirms the summary during the release

- **As a** maintainer cutting a release, **I want** the summary to be part of the release steps, **so that** it is reviewed before anyone sees it.
  - **Acceptance Criteria:**
    - [x] The release instructions ask for a release tag whose message is the theme line followed by a 1–3 sentence summary, worded as what changed for the user, not as change titles.
    - [x] The maintainer is asked to confirm the version, theme and summary together, before any file is edited.
    - [x] The final confirmation before publishing shows the summary again.
    - [x] The maintainer can preview the exact opening text of the release page before publishing.

### 2.3 The maintainer gets a draft to start from

- **As a** maintainer, **I want** a draft summary built from this release's changes, **so that** I edit instead of starting from nothing.
  - **Acceptance Criteria:**
    - [x] When I list the contents of the upcoming release, the output also contains a draft summary built from the added and changed entries, breaking changes first.
    - [x] The draft is labelled as a draft to rewrite into 1–3 sentences; it is never published on its own.
    - [x] Maintainer-only entries do not appear in the draft.
    - [x] When the release has only fixes, no draft is shown.

### 2.4 A release without a summary is stopped

- **As a** maintainer, **I want** a missing summary to stop the release, **so that** a page never ships with an empty opening.
  - **Acceptance Criteria:**
    - [x] Given the release tag has no message of its own, when the release starts, then it fails before anything is published, and the error says so. Text from the last change is never used in its place.
    - [x] Given the tag message has a theme but no summary, when the release starts, then it fails before anything is published, and the error says the summary is missing.
    - [x] The local preview fails with the same error, so the maintainer finds out before publishing.

---

## 3. Scope and Boundaries

### In-Scope

- The opening text of every new release page.
- The release instructions and the maintainer checklist.
- The stop on a missing tag message or summary.
- A draft summary to start from.

### Out-of-Scope

- Adding the summary to the changelog. It keeps its one-line theme.
- Rewriting release pages that already exist. If a page already exists for a version, its text is kept.
- Automatically judging the summary's wording or length. The maintainer's confirmation covers that.
