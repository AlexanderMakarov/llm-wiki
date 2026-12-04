# Functional Specification: Native-script names for paths and links

- **Roadmap Item:** [#383](https://github.com/AlexanderMakarov/llm-wiki/issues/383) — titles in non-Latin scripts must not collapse to digit-only or empty machine names; generalize beyond one alphabet
- **Status:** Approved
- **Author:** 4ellendger

---

## 1. Overview and Rationale (The "Why")

Operators add and browse documents whose titles are written in many scripts (Armenian, Russian, Chinese, and others). Today, when the product turns a title into a folder name or link path, non-Latin letters are often dropped. Names collapse to digits, collide, or fall back to meaningless ids — even though the readable title is still on the page and search already understands those titles.

**Desired outcome:** Wherever the product derives a **filesystem name** or a **URL path segment** from human text, it keeps letters from the original script (after light cleanup), using one shared rule. Latin transliteration tables per alphabet are not the strategy. If a particular disk refuses a name, the product falls back once to a stable hash-based name, keeps the real title on the document, and reports the fallback. Success: two different non-Latin titles no longer collide into the same digit-only folder; the same naming rule applies across add/build/site links.

## 2. Functional Requirements (The "What")

1. **One naming rule for paths and URLs**
   Any place that turns text into a single path segment or URL path segment uses the same conversion. Operators should not see one surface keep Armenian letters and another strip them.
   - **Acceptance Criteria:**
     - [ ] Given the same title text, the segment used under the docs folder and the segment used in the matching site URL agree (aside from normal URL encoding in the browser address bar).
     - [ ] A reader can state that path names and link segments follow one shared rule, from product docs or changelog.

2. **Keep original-script letters in the machine name**
   Letters outside Latin are allowed in those segments. The product does not rely on maintaining separate convert-to-Latin tables for each alphabet. Light cleanup still applies (spaces/punctuation folded, empty/`..`/separators rejected, length bounded so typical disks accept the name).
   - **Acceptance Criteria:**
     - [ ] Given a title that is only Armenian letters (and spaces), adding the document creates a folder/file name that still contains Armenian letters — not digits-only and not empty.
     - [ ] Given two different non-Latin titles that share the same digits (e.g. same month), their stored names differ.
     - [ ] Given a Latin title with accents (e.g. café-style), naming still works as it does for ordinary Latin titles today.

3. **Unsafe names never escape the vault docs area**
   Names that try to leave the docs root (`..`, absolute paths, embedded separators, empty names) are rejected or replaced by the safe fallback — never written outside the intended docs tree.
   - **Acceptance Criteria:**
     - [ ] Given a project or title crafted as a parent-directory escape, nothing is written outside the docs root, and the operator sees a clear failure or a safe fallback name inside the docs tree.

4. **Disk refusal → one shared hash fallback**
   If creating the preferred name fails because the filesystem rejects it, the product retries with a stable hash-based ASCII name derived from the original text. The document’s displayed title stays the original. This try-then-fallback behavior is one shared routine used wherever names are materialized on disk (not reinvented per feature).
   - **Acceptance Criteria:**
     - [ ] When a preferred name cannot be created on disk, the write lands under a stable `doc-…`-style (or equivalent) hash name, and the page title remains the original human title.
     - [ ] The same title always yields the same hash fallback.
     - [ ] The operator is told that the preferred name could not be used (error or explicit notice) — silent success with a mystery name is not enough.

5. **Search and reading stay on the human title**
   Finding and reading pages still use the document title and body. A native-script path or a hash fallback must not make the document unfindable by its title.
   - **Acceptance Criteria:**
     - [ ] After adding a document with a non-Latin title, searching that title still finds the document.
     - [ ] After a hash-fallback write, searching the original title still finds the document.

## 3. Scope and Boundaries

### In-Scope

- Shared conversion used for filesystem path segments and URL path segments across the app (DRY: one implementation, all call sites that build path/URL names from text)
- Shared try-create-on-disk → hash-fallback helper for materializing those names
- Docs/changelog describing the rule (native script kept; hash only when the disk refuses)
- Automated checks for non-Latin retention, collision avoidance, traversal rejection, and hash fallback
- Linux / normal Unicode-capable volumes (this operator environment)

### Out-of-Scope

- Windows-specific filename rules (reserved device names such as `CON`, legacy code-page volumes)
- Maintaining or expanding per-alphabet Latin transliteration tables as the primary strategy
- Renaming folders already created under old digit-only / collided names (no bulk migration required in this change)
- Fixing lossy **session project** names that come from encoded agent directory paths (separate concern called out on #383)
- LLM-based naming; new transliteration libraries
- Other roadmap items
