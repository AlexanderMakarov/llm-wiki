"""Repair Claude Code project slugs using the cwd saved in the vault."""

from __future__ import annotations

import os
import re
import shutil
from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import mkdtemp
from typing import Any
from urllib.parse import quote, unquote

from llmwiki._frontmatter import parse_frontmatter
from llmwiki.candidates import read_page_text, write_page_text
from llmwiki.convert import session_output_name
from llmwiki.migrate_source_page_paths import (
    _Backlinks,
    _frontmatter_lines,
    _link_rewriter,
    _rewrite_links,
    _rewrite_sources_list,
    _wiki_pages,
)
from llmwiki.path_names import ensure_under_root, is_safe_segment
from llmwiki.pipeline_lock import pipeline_lock
from llmwiki.reindex import reindex_wiki
from llmwiki.slugs import project_slug_from_native_cwd
from llmwiki.state_store import mtime_to_iso, resolve_sidecar_file, resolve_state_file, update_state
from llmwiki.synth.pipeline import _is_stub_page, is_log_page, refresh_synth_pending, synth_page_filename
from llmwiki.wikilinks import norm_page_key, wikilink_targets

_RAW_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-")
_MARKDOWN_HREF = re.compile(r"(?<=\]\()(<[^>\r\n]+>|[^\s)]+)")
_DISAMBIGUATOR = re.compile(r"^(.*)--([a-f0-9]{8})$")


@dataclass
class _Edit:
    source: Path | None
    target: Path
    text: str | Callable[[], str]
    preserve_mtime: bool = False


@dataclass
class _Session:
    raw_edit: _Edit
    project: str
    wiki_stem: str


def _set_fields(text: str, **fields: str) -> str:
    lines, end = _frontmatter_lines(text)
    for idx in range(1, end):
        line = lines[idx].rstrip("\r\n")
        key, _, _value = line.partition(":")
        if key in fields:
            lines[idx] = f"{key}: {fields.pop(key)}{lines[idx][len(line):]}"
    if not end:
        raise ValueError("cannot update project metadata without frontmatter")
    newline = "\r\n" if lines[0].endswith("\r\n") else "\n"
    lines[end:end] = [f"{key}: {value}{newline}" for key, value in fields.items()]
    return "".join(lines)


def _raw_text(path: Path, project: str, claim: str) -> str:
    # Load one transcript at a time during staging, even on a large vault.
    return _set_fields(read_page_text(path), project=project, source_file=claim)


def _plan_sessions(vault: Path) -> tuple[dict[str, _Session], dict[str, set[str]], set[str]]:
    sessions: dict[str, _Session] = {}
    projects: dict[str, set[str]] = defaultdict(set)
    still_used: set[str] = set()
    for path in sorted((vault / "raw" / "sessions").rglob("*.md")):
        ensure_under_root(path, vault)
        text = read_page_text(path)
        meta, _ = parse_frontmatter(text)
        old = str(meta.get("project") or path.parent.name)
        tags = meta.get("tags") or []
        tags = [tags] if isinstance(tags, str) else tags
        cwd = meta.get("cwd")
        new = project_slug_from_native_cwd(cwd) if isinstance(cwd, str) and isinstance(tags, list) and "claude-code" in tags else ""
        if not new or new == old or not is_safe_segment(old):
            still_used.add(old)
            continue

        # Keep legacy custom filenames. Current converter filenames embed
        # the project between the timestamp and the transcript's own slug.
        prefix = _RAW_PREFIX.match(path.name)
        target = path
        if prefix and path.name[prefix.end():].startswith(old + "-"):
            stored_slug = path.stem[prefix.end() + len(old) + 1:]
            hashed = _DISAMBIGUATOR.fullmatch(stored_slug) if stored_slug != meta.get("slug") else None
            slug, disambiguator = hashed.groups() if hashed else (stored_slug, "")
            stamp = prefix.group()[:-1]
            original_slug = str(meta.get("slug") or slug)
            if session_output_name(stamp, old, original_slug, disambiguator) == path.name:
                slug = original_slug
            target = path.with_name(session_output_name(stamp, new, slug, disambiguator))
        claim = target.relative_to(vault).as_posix()
        session = _Session(
            _Edit(path, target, partial(_raw_text, path, new, claim), preserve_mtime=True),
            new,
            synth_page_filename(meta, target.stem),
        )
        sessions[path.relative_to(vault).as_posix()] = session
        projects[old].add(new)
    if projects:
        for path in (vault / "raw" / "docs").rglob("*.md"):
            ensure_under_root(path, vault)
            meta, _ = parse_frontmatter(read_page_text(path))
            still_used.add(str(meta.get("project") or path.parent.name))
    return sessions, projects, still_used


def _project_page(project: str) -> str:
    return f'---\ntitle: "{project}"\ntype: project\nproject: {project}\n---\n\n# {project}\n'


def _plan_projects(
    wiki: Path,
    projects: dict[str, set[str]],
    still_used: set[str],
    contents: dict[Path, str],
    targets: dict[Path, Path],
) -> None:
    profiles = wiki / "projects"
    uses_by_new = defaultdict(set)
    for old, names in projects.items():
        for name in names:
            uses_by_new[name].add(old)

    for old, names in projects.items():
        path = profiles / f"{old}.md"
        if path not in contents:
            continue
        new = min(names)
        target = profiles / f"{new}.md"
        if (
            len(names) == 1 and old not in still_used and len(uses_by_new[new]) == 1
            and target not in contents
        ):
            meta, _ = parse_frontmatter(contents[path])
            fields = {"project": new}
            if meta.get("title") == old:
                fields["title"] = f'"{new}"'
                contents[path] = re.sub(rf"(?m)^# {re.escape(old)}(?=\r?$)", f"# {new}", contents[path], count=1)
            contents[path] = _set_fields(contents[path], **fields)
            targets[path] = target
        else:
            # No single destination can inherit references to this profile.
            # Keep its text and link to the projects that were recovered.
            links = "\n".join(f"- [[{name}]]" for name in sorted(names))
            contents[path] = contents[path].rstrip() + f"\n\n## Recovered projects\n\n{links}\n"

    renamed_profiles = set(targets.values())
    for new in sorted(uses_by_new):
        path = profiles / f"{new}.md"
        if path not in contents and path not in renamed_profiles:
            contents[path] = _project_page(new)


def _relative_href(page: Path, target: Path) -> str:
    return Path(os.path.relpath(target, page.parent)).as_posix()


def _rewrite_markdown_links(text: str, page: Path, dest: Path, targets: dict[Path, Path]) -> str:
    """Follow moved pages and rebase relative links inside a moved page."""
    def replace(match: re.Match[str]) -> str:
        href = match.group()
        wrapped = href.startswith("<")
        value = href[1:-1] if wrapped else href
        original, *rest = re.split(r"(?=[?#])", value, maxsplit=1)
        if not original or original.startswith("/") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", original):
            return href
        old = Path(os.path.abspath(page.parent / unquote(original)))
        new = targets.get(old, old)
        if old == new and (page.parent == dest.parent or not old.is_file()):
            return href
        relative = _relative_href(dest, new)
        if "%" in original or (not wrapped and any(c.isspace() or c in "()" for c in relative)):
            relative = quote(relative, safe="/._-")
        result = relative + "".join(rest)
        return f"<{result}>" if wrapped else result

    return _MARKDOWN_HREF.sub(replace, text)


def _plan_wiki(
    vault: Path,
    sessions: dict[str, _Session],
    projects: dict[str, set[str]],
    still_used: set[str],
) -> tuple[list[_Edit], set[str]]:
    wiki = vault / "wiki"
    pages = [path for path in _wiki_pages(wiki) if not is_log_page(path.name)]
    for path in pages:
        ensure_under_root(path, vault)
    original = {path: read_page_text(path) for path in pages}
    contents = original.copy()
    targets: dict[Path, Path] = {}
    complete: set[str] = set()
    for path, text in original.items():
        meta, _ = parse_frontmatter(text)
        claim = str(meta.get("source_file") or "").replace("\\", "/")
        project = str(meta.get("project") or "")
        is_source = path.relative_to(wiki).parts[0] == "sources"
        if claim not in sessions:
            if is_source:
                still_used.add(project or path.parent.name)
            continue
        session = sessions[claim]
        contents[path] = _set_fields(
            text, project=session.project, source_file=session.raw_edit.target.relative_to(vault).as_posix(),
        )
        if is_source:
            targets[path] = wiki / "sources" / session.project / f"{session.wiki_stem}.md"
            if not _is_stub_page(text):
                complete.add(claim)

    _plan_projects(wiki, projects, still_used, contents, targets)
    moves: list[dict[str, Any]] = [
        {
            "path": old, "dest": new, "to": new.relative_to(wiki).as_posix(),
            "old_stem": old.stem, "new_stem": new.stem,
        }
        for old, new in targets.items() if old != new
    ]
    bare, qualified, shared = _link_rewriter(moves, pages, wiki, qualify_targets=True)
    final_stems = Counter(norm_page_key(targets.get(path, path).stem) for path in contents)
    prefer_bare = frozenset(
        move["new_stem"] for move in moves if final_stems[norm_page_key(move["new_stem"])] == 1
    )
    bare = {
        key: move for key, move in bare.items()
        if move is None or move["new_stem"] != key or key not in prefer_bare
    }
    old_stems = Counter(norm_page_key(path.stem) for path in pages)
    normalised = {
        norm_page_key(key): move for key, move in bare.items()
        if move and norm_page_key(key) and old_stems[norm_page_key(key)] == 1
    }

    def source_reference(move: dict[str, Any]) -> dict[str, Any]:
        if move["new_stem"] in prefer_bare or not move["to"].startswith("sources/"):
            return move
        locator = move["to"].removeprefix("sources/").removesuffix(".md")
        return {**move, "new_stem": locator}

    sources = {key: source_reference(move) if move else None for key, move in bare.items()}
    for move in moves:
        old = move["path"].relative_to(wiki).as_posix()
        if not old.startswith("sources/"):
            continue
        reference = source_reference(move)
        for alias in (old, old.removeprefix("sources/"), f"wiki/{old}"):
            sources[alias] = sources[alias.removesuffix(".md")] = reference

    raw_targets = {vault / claim: session.raw_edit.target for claim, session in sessions.items()}
    markdown_targets = targets | raw_targets
    backlinks = _Backlinks(shared, {move["path"] for move in moves}, original.get)
    edits: list[_Edit] = []
    for path, text in contents.items():
        dest = targets.get(path, path)
        text = _rewrite_markdown_links(text, path, dest, markdown_targets)

        def resolve_shared(name: str, page: Path = path) -> tuple[str, dict[str, Any] | None]:
            return backlinks.resolve(name, page)

        def resolve_source(name: str) -> tuple[str, dict[str, Any] | None]:
            status, move = resolve_shared(name)
            return status, source_reference(move) if move else None

        def qualified_href(move: dict[str, Any], page: Path = dest) -> str:
            if move["new_stem"] in prefer_bare:
                return ""
            return quote(_relative_href(page, move["dest"]), safe="/._-")

        variants = {
            name: normalised[norm_page_key(name)]
            for name in wikilink_targets(text)
            if "/" not in name and norm_page_key(name) in normalised
        }
        text, _, unresolved_links, _ = _rewrite_links(
            text, bare | variants, qualified, {}, resolve_shared,
            prefer_bare=prefer_bare, qualified_href=qualified_href,
        )
        text, _, unresolved_sources, _ = _rewrite_sources_list(text, sources, resolve_source)
        for name in unresolved_links.keys() | unresolved_sources.keys():
            if not final_stems[norm_page_key(name)]:
                raise ValueError(f"cannot resolve reference to {name} in {path.relative_to(vault)}")
        if dest != path or text != original.get(path):
            edits.append(_Edit(path if path in original else None, dest, text))
    return edits, complete


def _check_targets(vault: Path, edits: list[_Edit]) -> None:
    seen: set[Path] = set()
    state = resolve_state_file(vault)
    for path in (vault / "wiki" / "index.md", state, resolve_sidecar_file(state)):
        ensure_under_root(path, vault)
        if path.is_symlink():
            raise ValueError(f"project slug migration cannot edit a symlink: {path.relative_to(vault)}")
    for edit in edits:
        target = ensure_under_root(edit.target, vault)
        if target in seen or (edit.target != edit.source and (edit.target.exists() or edit.target.is_symlink())):
            raise ValueError(f"project slug destination already exists: {edit.target.relative_to(vault)}")
        if edit.target.is_symlink() or (edit.source and edit.source.is_symlink()):
            raise ValueError(f"project slug migration cannot edit a symlink: {edit.target.relative_to(vault)}")
        seen.add(target)


def _move_synth_state(vault: Path, sessions: dict[str, _Session], complete: set[str]) -> None:
    def move_keys(state: dict[str, Any]) -> dict[str, Any]:
        files = state["synth"]["files"]
        for claim, session in sessions.items():
            old_key = claim.removeprefix("raw/sessions/")
            new_key = session.raw_edit.target.relative_to(vault / "raw" / "sessions").as_posix()
            mtime = files.pop(old_key, None)
            if mtime is None and claim in complete:
                mtime = mtime_to_iso(session.raw_edit.target.stat().st_mtime)
            if mtime is not None:
                files.setdefault(new_key, mtime)
        return state

    update_state(move_keys, resolve_state_file(vault))


def _apply(vault: Path, edits: list[_Edit], sessions: dict[str, _Session], complete: set[str]) -> None:
    # Stage every write before touching the vault. Retain originals until the
    # catalog and synth state are also updated, so an I/O error can roll back.
    staged = Path(mkdtemp(prefix=".llmwiki-project-slugs-", dir=vault))
    undo = ExitStack()
    try:
        for i, edit in enumerate(edits):
            path = staged / f"staged-{i}"
            write_page_text(path, edit.text() if callable(edit.text) else edit.text)
            if edit.source is not None:
                shutil.copymode(edit.source, path)
                if edit.preserve_mtime:
                    stat = edit.source.stat()
                    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        for i, edit in enumerate(edits):
            if edit.source is not None:
                backup = staged / "originals" / edit.source.relative_to(vault)
                backup.parent.mkdir(parents=True, exist_ok=True)
                edit.source.replace(backup)
                undo.callback(backup.replace, edit.source)
            edit.target.parent.mkdir(parents=True, exist_ok=True)
            (staged / f"staged-{i}").replace(edit.target)
            undo.callback(edit.target.unlink, missing_ok=True)

        state = resolve_state_file(vault)
        for path in (vault / "wiki" / "index.md", state, resolve_sidecar_file(state)):
            if path.is_file():
                backup = staged / "pre-refresh" / path.relative_to(vault)
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, backup)
                undo.callback(backup.replace, path)
            else:
                undo.callback(path.unlink, missing_ok=True)
        reindex_wiki(vault / "wiki")
        _move_synth_state(vault, sessions, complete)
        refresh_synth_pending(
            raw_dir=vault / "raw" / "sessions", wiki_sources_dir=vault / "wiki" / "sources",
            state_file=state,
        )
    except BaseException:
        try:
            undo.close()
        except OSError as exc:
            raise OSError(f"rollback incomplete, originals saved in {staged}: {exc}") from exc
        shutil.rmtree(staged)
        raise
    else:
        undo.pop_all()
        shutil.rmtree(staged)


def run_migration(vault: Path, *, dry_run: bool = False) -> None:
    vault = vault.resolve()
    with nullcontext() if dry_run else pipeline_lock(vault):
        sessions, projects, still_used = _plan_sessions(vault)
        if not sessions:
            print("No Claude Code project slugs to migrate.")
            return
        wiki_edits, complete = _plan_wiki(vault, sessions, projects, still_used)
        edits = [*(session.raw_edit for session in sessions.values()), *wiki_edits]
        _check_targets(vault, edits)
        for edit in edits:
            target = edit.target.relative_to(vault)
            if edit.source is None:
                print(f"  create {target}")
            elif edit.source != edit.target:
                print(f"  {edit.source.relative_to(vault)} -> {target}")
            else:
                print(f"  update {target}")
        if not dry_run:
            _apply(vault, edits, sessions, complete)
        verb = "Would migrate" if dry_run else "Migrated"
        print(f"{verb} {len(sessions)} Claude Code sessions.")
