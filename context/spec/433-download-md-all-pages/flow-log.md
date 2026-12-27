# Flow log — #433 Download .md on every document and wiki page

- **Issue:** https://github.com/AlexanderMakarov/llm-wiki/issues/433
- **Branch:** `feat/433-download-md-all-pages`
- **WT:** `.claude/worktrees/feat-433-download-md-all-pages`
- **TMP_VAULT:** `.claude/worktrees/feat-433-download-md-all-pages/.worktree-vault`
- **MAIN:** `<main checkout>`

## fetch-ticket / resume-detection

Issue open, enhancement, no comments. No prior spec, branch, or PR.

## workspace

Worktree created from `origin/main` with a throwaway vault.

## specs

User accepted both documents. Status: Approved. Decisions:

- Existing pages only: documents, topics, projects. No overview or source-summary pages.
- The button links to the original file in the vault. No extra Markdown copies in the site.
- No button over a web server or for a site built outside the vault. The user accepted this for the demo.
- A document stored as numbered files gets one button per file.
- No Copy as markdown. Right-click "Copy link address" gives the original's address.
- From disk, Chromium opens the file instead of saving it. Accepted.

`tasks.md`: four slices. Next: implement.
