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

## implement

All four slices done. New module `llmwiki/render/page_actions.py`; used by topic, project, and document pages. Acceptance tests: `tests/test_vault_download_links_acceptance.py`.

## verify

All functional criteria met on the throwaway vault (demo data, seeded project pages). 109 of 109 vault links resolve. Chromium: click opens the original from disk; row hidden in print and over HTTP; button style equals the session page in light, dark, and at 390px. `ruff` and full `pytest` pass. A raw document whose name has a space gets no site page at all; this predates the change. Next: smoke confirm, then local review.

## smoke

User checked the live site and confirmed. Feedback: project pages lead to near-empty auto-generated stubs. Applied: no button while a project page is an untouched stub. Filed #463 to fill project pages.

## local-review

Review file (gitignored): `context/spec/433-download-md-all-pages/review.md`. Verdict: Approve. 0 blockers, 3 nits. Keep/drop: user kept all three; all applied. `ruff` and full `pytest` pass.

## commit-push

Issue link: `Closes #433`. The user narrowed the scope in the accepted spec: existing pages only, opened from disk, no copies. Nothing the issue still owns remains. Next: open the PR and wait for CI.
