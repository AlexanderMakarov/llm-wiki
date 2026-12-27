# Functional Specification: Download .md on every document and wiki page

- **Roadmap Item:** GitHub issue [#433](https://github.com/AlexanderMakarov/llm-wiki/issues/433) — Add Download .md action to all document and wiki pages on the static site
- **Status:** Completed
- **Author:** Alexander Makarov

---

## 1. Overview and Rationale (The "Why")

A reader who opens a session page can get its Markdown with one click. A reader who opens a document, an entity, a concept, or a project cannot. They have to find the file in the vault by hand.

Every page that shows a Markdown file from the vault should lead to that file. Success means the vault's owner can go from any such page straight to the original, or copy its address into another program.

---

## 2. Functional Requirements (The "What")

### 2.1 Wiki pages and documents

- **As a** vault owner reading my site from disk, **I want** a **Download .md** button that leads to the original file, **so that** I can open it, copy it, or give it to an assistant.
  - **Acceptance Criteria:**
    - [x] When I open a document page, I see **Download .md** above the document text, and clicking it gives me the original document from the vault.
    - [x] When I open a topic page (entity, concept, synthesis, or other) that a wiki page describes, I see **Download .md** above its content, and clicking it gives me that wiki page.
    - [x] When I open a project page that has a wiki page, I see **Download .md**, and clicking it gives me that wiki page.
    - [x] When I open a topic or project page that no wiki page describes, I see no button.
    - [x] Given a project whose wiki page still holds only the auto-generated note, when I open its page, I see no button. It appears once the page has other content.
    - [x] When I right-click the button and choose the browser's "Copy link address", I get the address of the original file, and it opens when I paste it into the browser on the same computer.
    - [x] The build adds no extra copies of Markdown files to the site.

Some browsers, Chrome among them, open the file instead of saving it when the site is opened from disk. That is accepted.

### 2.2 Long documents stored as numbered files

Older versions stored one long document as several numbered files. New documents are always one file.

- Such a document still reads as one page, so its page leads to each of its files.
  - **Acceptance Criteria:**
    - [x] Given a document stored as three files, when I open its page, I see **Download part 1 .md**, **Download part 2 .md**, and **Download part 3 .md**, in reading order, each leading to its own file.

### 2.3 Look and reliability

- The button looks the same everywhere and never leads nowhere.
  - **Acceptance Criteria:**
    - [x] The button matches the one on session pages in shape, colour, and spacing, in light and dark themes and on a phone-sized screen.
    - [x] When I print a page, the button does not appear.
    - [x] The button works for pages whose names use non-Latin letters or spaces.
    - [x] Given I opened the site from a web server, I see no button, because a web server cannot reach the vault.
    - [x] Given the site was built outside the vault, as the public demo is, the pages have no button and do not reveal where the vault is.
    - [x] Session pages keep their current buttons and behaviour.

---

## 3. Scope and Boundaries

### In-Scope

- **Download .md** on document, topic, and project pages of a site inside its vault, opened from disk.
- The UI reference describes the button.

### Out-of-Scope

- Downloads from a web server or from a site built outside the vault. They would need a second copy of every file.
- Filling project wiki pages with sessions and topics. That is issue [#463](https://github.com/AlexanderMakarov/llm-wiki/issues/463).
- New site pages for the wiki overview and for source summaries. The site has no page for either today.
- **Copy as markdown** on these pages. The issue marks it optional; copying the file's address covers the need.
- Opening the file in a file manager. Browsers block it.
- List and dashboard pages, the README and Contributing pages, and the Docs section.
