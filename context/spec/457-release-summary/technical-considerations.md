# Technical Specification: Every release page opens with a plain summary

- **Functional Specification:** [functional-spec.md](functional-spec.md)
- **Status:** Completed
- **Author(s):** Alexander Makarov

---

## 1. High-Level Technical Approach

The release tag becomes annotated: its subject is the theme, its body is the summary. `scripts/release_contents.py` gains a mode that turns that message into the opening text of the release page, or fails. The maintainer runs it on the local tag as the preview; the three tag-triggered workflows run it as the gate. `release.yml` passes its output to `gh release create --notes-file … --generate-notes`, and `gh` puts it before the generated list. No product code under `llmwiki/` changes.

`gh --notes-from-tag` is not used: `gh` rejects it together with `--generate-notes`, and it falls back to the commit message on a lightweight tag.

---

## 2. Proposed Solution & Implementation Plan (The "How")

### `scripts/release_contents.py`

- **Without arguments:** same output as today, plus a **Draft summary** block after the groups and before the version hint. It joins the `Release note:` text of Added and Changed entries, breaking first, falling back to the entry title and dropping `(#N)` references. Maintainer-only entries are left out. No Added/Changed entries → no block. The label says to rewrite it into 1–3 sentences.
- **`--notes vX.Y.Z`:** prints the opening text to stdout.
  - Reads the tag's object type, subject and body from git.
  - The subject becomes the bold lead `**llmwiki X.Y.Z: <theme>.**`. A final period is not doubled. The body follows on the same line.
  - Then an `**Upgrading:**` paragraph linking to `docs/UPGRADING.md` at the tag. The link is absolute, because relative links do not resolve on a release page. The repository comes from `GITHUB_REPOSITORY` when set, else `AlexanderMakarov/llm-wiki`.
  - Unknown tag, lightweight tag or empty body → error on stderr naming the problem and the fix, exit 1, nothing on stdout. A tag with an empty message fails as having no summary, so a missing theme needs no error of its own.

### Workflows

| Workflow | Change |
|---|---|
| `release.yml` | `build` fetches the tag object and runs `--notes` before building, then uploads the result as a `release-notes` artifact. `github-release` already downloads all artifacts; it adds `--notes-file` next to `--generate-notes`. |
| `docker-publish.yml` | The same check before the registry login, on tag push only. A manual rebuild of an old lightweight tag must keep working. |
| `pages.yml` | The same check in `build`, on tag push only, for the same reason. |

Each check fetches `refs/tags/<tag>` explicitly, because a checkout of a tag push can leave the local tag pointing at the commit, without its message.

Every other job in `release.yml` needs a successful `build`, so a failed check stops PyPI, signing and the GitHub Release. An already existing release still only gets assets uploaded; its text is kept.

### Release instructions

`.claude/skills/release/SKILL.md`, `docs/maintainers/RELEASE_PROCESS.md` and `.claude/commands/release.md`:

- Propose the summary with the version and theme, starting from the draft; confirm all three together before any edit.
- Tag with `git tag -a vX.Y.Z -F -` and a quoted heredoc: theme, blank line, summary. With `-m "…"` the shell would run backticked commands in the summary.
- Run `--notes vX.Y.Z` on the local tag; show its output at the human gate. Until the push, a wording fix is a local re-tag.
- The manual fallback command uses the same notes file.
- After the push, check that the page opens with the summary.

`docs/deploy/pypi-publishing.md` and `scripts/check-release-artifacts.sh` show one-line tag commands that would now fail the check; both get the two-part message.

`CHANGELOG.md` gets one maintainer-only entry under Unreleased → Changed.

---

## 3. Impact and Risk Analysis

- **System Dependencies:** `gh` on the runner must support `--notes-file` with `--generate-notes`; `gh release create --help` documents that given notes are prepended.
- **Risk: a tag fails its check.** Nothing is published, but the tag is public and must not be moved. Mitigation: the local preview runs on the tag before it is pushed. Recovery is a forward patch version.
- **Risk: past tags are lightweight.** `--notes` fails for v2.5.0 and older. The check runs only on new tag pushes, so no past release is affected.
- **Risk: the theme is written twice**, in the changelog and in the tag. The human gate shows both.

---

## 4. Testing Strategy

- Extend `tests/test_release_contents.py`: against real tags in a temporary git repository — opening text for an annotated tag; one failing case each for an unknown tag, a lightweight tag and a tag without a body, asserting exit code, error and empty stdout; draft content, exclusions and absence.
- Extend `tests/test_release_pipeline.py`, `tests/test_docker.py` and `tests/test_pages_deploy.py`: the check runs before anything is published, and is skipped on manual dispatch where that exists.
- Manual: render a sample tag in a throwaway repository. The first real page can only be confirmed at the next release.
