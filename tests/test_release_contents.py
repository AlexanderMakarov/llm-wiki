"""``scripts/release_contents.py`` — what the next release ships (#302) and how its page opens (#457)."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "release_contents.py"
_RELEASE_SUBJECT = re.compile(r"^release\(v\d+\.\d+\.\d+\):")


def _head_is_release_commit(repo: Path = REPO) -> bool:
    """True when HEAD is a ``release(vX.Y.Z): …`` cut commit.

    Only those commits empty ``## [Unreleased]`` by design; every other commit
    must still keep parseable Unreleased entries so format drift is caught
    before the next cut.
    """
    try:
        subject = subprocess.check_output(
            ["git", "log", "-1", "--format=%s"],
            cwd=repo,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return False
    return bool(_RELEASE_SUBJECT.match(subject))

CHANGELOG = """# Changelog

## [Unreleased]

### Added

- **Shell completion (#1)** — details.
  - *Release note:* TAB completes commands (#1).
- **Gate script (#2)** — details.
  - *Release note:* Maintainers only: a gate (#2).

### Changed

- **Breaking:** **Add stops synthesizing (#3)** — details.
  - *Release note:* Pass --synthesize (#3).
- **Faster search (#4)** — details.

### Fixed

### Removed

- **Old kit (#5)** — details.

## [2.3.0] — 2026-09-08

### Added

- **Released thing (#9)** — details.
"""


@pytest.fixture(scope="module")
def contents():
    spec = importlib.util.spec_from_file_location("release_contents", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_parses_only_unreleased_entries_with_their_notes(contents):
    entries = contents.parse_unreleased(CHANGELOG)
    assert [(e["title"], e["section"], e["breaking"]) for e in entries] == [
        ("Shell completion (#1)", "Added", False),
        ("Gate script (#2)", "Added", False),
        ("Add stops synthesizing (#3)", "Changed", True),
        ("Faster search (#4)", "Changed", False),
        ("Old kit (#5)", "Removed", False),
    ]
    assert entries[0]["note"] == "TAB completes commands (#1)."
    assert contents._maintainer_only(entries[1])


def test_render_leads_with_breaking_and_folds_maintainer_entries(contents):
    text = contents.render(contents.parse_unreleased(CHANGELOG), contents.last_version(CHANGELOG))
    order = [text.index(h) for h in ("**Breaking**", "**Added**", "**Changed**", "**Removed**")]
    assert order == sorted(order)
    assert "- Add stops synthesizing (#3) — Pass --synthesize (#3)." in text
    assert "**Maintainer-only** (1): Gate script (#2)" in text
    assert "- Gate script (#2)" not in text
    assert "**Fixed**" not in text
    assert "last release 2.3.0" in text
    assert "semver major 3.0.0; a minor would be 2.4.0" in text


def test_head_is_release_commit_matches_release_subject_only():
    assert _RELEASE_SUBJECT.match("release(v2.4.0): bump version + CHANGELOG")
    assert not _RELEASE_SUBJECT.match("fix: allow empty Unreleased after a tagged cut")
    assert not _RELEASE_SUBJECT.match("chore: retrigger Actions after post-tag CI fix")


def test_real_changelog_parses(contents):
    """The script must keep up with the live CHANGELOG's entry format.

    Empty Unreleased is allowed **only** on a ``release(vX.Y.Z):`` commit (the
    cut that promotes Unreleased into a versioned section). On every other
    commit Unreleased must still yield entries. Release commits with an empty
    Unreleased still require the newest versioned section to parse.
    """
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = contents.parse_unreleased(text)
    assert all(e["section"] in contents.SECTIONS for e in entries)
    if entries:
        return
    assert _head_is_release_commit(), (
        "Unreleased section yielded no entries — allowed only on a "
        "release(vX.Y.Z): commit; add CHANGELOG Unreleased bullets for "
        "this change or cut a release"
    )
    last = contents.last_version(text)
    assert last is not None, "CHANGELOG has no versioned section"
    major, minor, patch = last
    heading = f"## [{major}.{minor}.{patch}]"
    start = text.find(heading)
    assert start >= 0, f"missing {heading}"
    end = text.find("\n## [", start + 1)
    body = text[start : end if end > 0 else len(text)]
    assert any(contents._ENTRY.match(line) for line in body.splitlines()), (
        f"{heading} has no parseable release entries"
    )


# ─── Draft summary (#457) ─────────────────────────────────────────────


def test_draft_summary_joins_public_added_and_changed_notes_breaking_first(contents):
    """The draft reads as sentences, without issue references, maintainer-only or removed entries."""
    text = contents.render(contents.parse_unreleased(CHANGELOG), contents.last_version(CHANGELOG))
    _, _, after = text.partition("**Draft summary**")
    label, draft = after.splitlines()[:2]
    assert "rewrite it into 1–3 sentences" in label
    assert draft == "Pass --synthesize. TAB completes commands. Faster search."
    assert text.index("**Removed**") < text.index("**Draft summary**") < text.index("**Version:**")


def test_no_draft_summary_when_the_release_has_only_fixes(contents):
    """A fixes-only release prints its groups and no draft."""
    changelog = "## [Unreleased]\n\n### Fixed\n\n- **A crash (#6)** — details.\n  - *Release note:* No crash (#6).\n"
    text = contents.render(contents.parse_unreleased(changelog), (2, 3, 0))
    assert "- A crash (#6)" in text
    assert "Draft summary" not in text


# ─── Release page opening text from a tag message (#457) ──────────────

SIGNATURE = "-----BEGIN PGP SIGNATURE-----\n\nc2lnbmF0dXJl\n-----END PGP SIGNATURE-----\n"


def _git(repo: Path, *args: str, stdin: str | None = None) -> str:
    """Run git in ``repo`` with a fixed identity and no user or system config."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, input=stdin, capture_output=True, encoding="utf-8", check=True
    ).stdout.strip()


@pytest.fixture(scope="module")
def tagged_repo(tmp_path_factory) -> Path:
    """A repository with one tag per message shape the script has to handle."""
    repo = tmp_path_factory.mktemp("tagged")
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "commit subject", "-m", "commit body")
    _git(repo, "tag", "-a", "v1.0.0", "-m", "Self-healing installs", "-m", "Doctor repairs installs.")
    _git(repo, "tag", "-a", "v1.0.1", "-m", "Ends with a period.", "-m", "First line\nwrapped here.\n\nSecond part.")
    _git(repo, "tag", "v1.1.0")
    _git(repo, "tag", "-a", "v1.2.0", "-m", "Theme only")
    _git(repo, "tag", "-a", "v1.2.1", "-m", "")
    head = _git(repo, "rev-parse", "HEAD")
    for tag, message in (("v1.3.0", "Signed theme\n\nSigned summary.\n"), ("v1.3.1", "Signed theme only\n")):
        header = f"object {head}\ntype commit\ntag {tag}\ntagger Test <test@example.com> 1700000000 +0000\n\n"
        signed = _git(repo, "mktag", stdin=header + message + SIGNATURE)
        _git(repo, "update-ref", f"refs/tags/{tag}", signed)
    return repo


def _notes(repo: Path, tag: str, repository: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT")}
    if repository:
        env["GITHUB_REPOSITORY"] = repository
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--notes", tag],
        cwd=repo, env=env, capture_output=True, encoding="utf-8", check=False,
    )


def test_notes_open_with_theme_and_summary_then_link_the_upgrade_guide_at_the_tag(tagged_repo):
    """The page opens with the tag's theme and summary, then links that release's upgrade guide."""
    result = _notes(tagged_repo, "v1.0.0")
    assert result.returncode == 0, result.stderr
    lead, upgrading = result.stdout.strip().split("\n\n")
    assert lead == "**llmwiki 1.0.0: Self-healing installs.** Doctor repairs installs."
    assert upgrading.startswith("**Upgrading:**")
    assert "(https://github.com/AlexanderMakarov/llm-wiki/blob/v1.0.0/docs/UPGRADING.md)" in upgrading


def test_notes_link_the_repository_the_workflow_runs_in(tagged_repo):
    """A fork's release page links the fork's own upgrade guide."""
    result = _notes(tagged_repo, "v1.0.0", repository="someone/fork")
    assert "(https://github.com/someone/fork/blob/v1.0.0/docs/UPGRADING.md)" in result.stdout


def test_notes_unwrap_lines_keep_paragraphs_and_do_not_double_the_period(tagged_repo):
    """A hard-wrapped summary becomes one line per paragraph; the theme's own period is kept as is."""
    result = _notes(tagged_repo, "v1.0.1")
    assert result.stdout.startswith(
        "**llmwiki 1.0.1: Ends with a period.** First line wrapped here.\n\nSecond part.\n\n**Upgrading:**"
    )


def test_notes_leave_a_tag_signature_out(tagged_repo):
    """A signed tag publishes its message, never its signature block."""
    result = _notes(tagged_repo, "v1.3.0")
    assert result.stdout.startswith("**llmwiki 1.3.0: Signed theme.** Signed summary.\n\n**Upgrading:**")
    assert "SIGNATURE" not in result.stdout


@pytest.mark.parametrize(
    ("tag", "problem", "fix"),
    [
        ("v9.9.9", "does not exist", "git tag -a v9.9.9"),
        ("v1.1.0", "lightweight", "git tag -f -a v1.1.0"),
        ("v1.2.0", "no summary", "git tag -f -a v1.2.0"),
        ("v1.2.1", "no summary", "git tag -f -a v1.2.1"),
        ("v1.3.1", "no summary", "git tag -f -a v1.3.1"),
        ("1.0.0", "not a release tag", "vMAJOR.MINOR.PATCH"),
        ("v1.0.*", "not a release tag", "vMAJOR.MINOR.PATCH"),
    ],
    ids=["unknown", "lightweight", "theme only", "empty message", "signed theme only", "no v", "pattern"],
)
def test_notes_fail_without_a_usable_tag_message(tagged_repo, tag, problem, fix):
    """A tag that cannot open the page exits 1, names the problem and the fix, and prints no text."""
    result = _notes(tagged_repo, tag)
    assert result.returncode == 1
    assert result.stdout == ""
    assert problem in result.stderr
    assert fix in result.stderr


def test_notes_report_a_git_failure(tmp_path):
    """Outside a git repository the error says git failed, not that the tag is missing."""
    result = _notes(tmp_path, "v1.0.0")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "git could not read tag v1.0.0" in result.stderr
