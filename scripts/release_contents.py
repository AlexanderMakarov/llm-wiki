#!/usr/bin/env python3
"""Print what the next release ships, or the opening text of its release page.

Without arguments: CHANGELOG Unreleased entries, Breaking first, then Added /
Changed / Fixed / Removed; maintainer-only notes folded to one line; a draft
summary to rewrite; semver hint from the last released heading.

With ``--notes``: the opening text of the GitHub Release page, built from the
annotated tag's message in the current git repository. Exits 1 when the tag
carries no summary, so the release workflows use it as their gate.

    python3 scripts/release_contents.py
    python3 scripts/release_contents.py --notes vX.Y.Z
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
SECTIONS = ("Added", "Changed", "Fixed", "Removed")
DRAFT_SECTIONS = ("Added", "Changed")
DEFAULT_REPOSITORY = "AlexanderMakarov/llm-wiki"

_ENTRY = re.compile(r"^- (?P<breaking>\*\*Breaking:\*\* )?\*\*(?P<title>.+?)\*\*")
_NOTE = re.compile(r"^\s+- \*Release note:\*\s*(?P<note>.+)$")
_VERSION = re.compile(r"^## \[(\d+)\.(\d+)\.(\d+)\]", re.MULTILINE)
_ISSUE_REFS = re.compile(r"\s*\(#\d+(?:\s*[,/]\s*#\d+)*\)")
_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")


class NotesError(Exception):
    """The tag cannot provide the release page's opening text."""


def parse_unreleased(text: str) -> list[dict[str, object]]:
    """Entries under ``## [Unreleased]`` as ``{title, section, breaking, note}``."""
    start = text.find("## [Unreleased]")
    if start < 0:
        return []
    end = text.find("\n## [", start + 1)
    body = text[start:end if end > 0 else len(text)]
    entries: list[dict[str, object]] = []
    section = ""
    for line in body.splitlines():
        if line.startswith("### "):
            section = line[4:].strip()
            continue
        m = _ENTRY.match(line)
        if m and section:
            entries.append({
                "title": m["title"],
                "section": section,
                "breaking": bool(m["breaking"]),
                "note": "",
            })
            continue
        n = _NOTE.match(line)
        if n and entries:
            entries[-1]["note"] = n["note"].strip()
    return entries


def last_version(text: str) -> tuple[int, int, int] | None:
    m = _VERSION.search(text)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def _maintainer_only(entry: dict[str, object]) -> bool:
    return str(entry["note"]).lower().startswith("maintainers only")


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else f"{text}."


def draft_summary(entries: list[dict[str, object]]) -> str:
    """Join the public Added / Changed notes, breaking first; empty when there are none."""
    picked = [e for e in entries if e["section"] in DRAFT_SECTIONS and not _maintainer_only(e)]
    picked.sort(key=lambda e: not e["breaking"])
    texts = (_ISSUE_REFS.sub("", str(e["note"] or e["title"])).strip() for e in picked)
    return " ".join(_sentence(text) for text in texts)


def _tag_message(tag: str) -> tuple[str, str]:
    """Return the annotated tag's subject and body, without any signature."""
    # `contents:body` leaves the signature out; `body` would include it.
    result = subprocess.run(
        [
            "git", "for-each-ref",
            "--format=%(objecttype)%00%(contents:subject)%00%(contents:body)",
            f"refs/tags/{tag}",
        ],
        capture_output=True, encoding="utf-8", check=False,
    )
    if result.returncode != 0:
        raise NotesError(f"git could not read tag {tag}: {result.stderr.strip()}")
    # A file, not `-m "..."`: the shell would run backticked commands in the summary.
    message = "-F <file>, where the file holds the theme, a blank line and the summary"
    if not result.stdout:
        raise NotesError(f"tag {tag} does not exist here. Create it: git tag -a {tag} {message}")
    object_type, subject, body = result.stdout.split("\0", 2)
    retag = (
        f"Before the push, re-tag: git tag -f -a {tag} {message}. "
        "Never move a pushed tag; cut a new patch version instead."
    )
    if object_type != "tag":
        raise NotesError(f"tag {tag} is lightweight, so it has no message of its own. {retag}")
    if not body.strip():
        raise NotesError(f"tag {tag} has no summary after its theme line. {retag}")
    return subject.strip(), body.strip()


def release_notes(tag: str, repository: str) -> str:
    """Return the release page's opening text for ``tag``; raise ``NotesError`` without one."""
    if not _TAG.fullmatch(tag):
        raise NotesError(f"{tag!r} is not a release tag; expected vMAJOR.MINOR.PATCH.")
    theme, body = _tag_message(tag)
    # A release page renders every newline as a line break, so unwrap each paragraph.
    summary = "\n\n".join(" ".join(p.split()) for p in re.split(r"\n\s*\n", body))
    guide = f"https://github.com/{repository}/blob/{tag}/docs/UPGRADING.md"
    return (
        f"**llmwiki {tag[1:]}: {_sentence(theme)}** {summary}\n\n"
        f"**Upgrading:** read the [upgrade guide]({guide}) before the first `sync` or `build`.\n"
    )


def render(entries: list[dict[str, object]], last: tuple[int, int, int] | None) -> str:
    lines: list[str] = []

    def group(title: str, items: list[dict[str, object]]) -> None:
        if not items:
            return
        lines.append(f"**{title}** ({len(items)})")
        for e in items:
            note = str(e["note"])
            lines.append(f"- {e['title']}" + (f" — {note}" if note else ""))
        lines.append("")

    public = [e for e in entries if not _maintainer_only(e)]
    group("Breaking", [e for e in public if e["breaking"]])
    for section in SECTIONS:
        group(section, [e for e in public if e["section"] == section and not e["breaking"]])
    internal = [e for e in entries if _maintainer_only(e)]
    if internal:
        titles = "; ".join(str(e["title"]) for e in internal)
        lines.append(f"**Maintainer-only** ({len(internal)}): {titles}")
        lines.append("")

    draft = draft_summary(entries)
    if draft:
        lines.append("**Draft summary** (a draft: rewrite it into 1–3 sentences on what changed for the user)")
        lines.append(draft)
        lines.append("")

    if last is not None:
        major, minor, patch = last
        breaking = sum(1 for e in entries if e["breaking"])
        if breaking:
            hint = (
                f"{breaking} Breaking entr{'y' if breaking == 1 else 'ies'} → "
                f"semver major {major + 1}.0.0; a minor would be {major}.{minor + 1}.0."
            )
        else:
            hint = f"No Breaking entries → minor {major}.{minor + 1}.0 (or patch if only fixes)."
        lines.append(f"**Version:** last release {major}.{minor}.{patch}. {hint}")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    """Print the release contents, or the release page's opening text with ``--notes``."""
    parser = argparse.ArgumentParser(description="Release contents and release page opening text.")
    parser.add_argument(
        "--notes", metavar="vX.Y.Z",
        help="print the release page's opening text from this annotated tag's message",
    )
    args = parser.parse_args(argv)
    if args.notes is not None:
        repository = os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPOSITORY
        try:
            notes = release_notes(args.notes, repository)
        except NotesError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        sys.stdout.write(notes)
        return 0

    text = CHANGELOG.read_text(encoding="utf-8")
    entries = parse_unreleased(text)
    if not entries:
        print("CHANGELOG.md has no Unreleased entries — nothing to release.", file=sys.stderr)
        return 1
    sys.stdout.write(render(entries, last_version(text)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
