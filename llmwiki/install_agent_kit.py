"""Copy packaged slash commands and skills into an agent directory (#109).

The kit lives at ``llmwiki/agent_kit/{commands,skills}/`` and ships inside
the installable package. ``llmwiki install-agent-kit --dest PATH`` copies
those two folders beneath ``PATH`` (so ``--dest .claude`` lands files where
Claude Code looks) and reports every path it writes.

A destination file is classified three ways. One that differs is weighed
against the digest ``dest/.llmwiki-agent-kit.json`` records for that path,
which is the only evidence of what llmwiki itself put there:

* **unchanged** — the content already matches the kit, so the file is left
  alone.
* **outdated** — the content is the revision the manifest records, so the
  file is our own stale copy. It is reported as outdated, naming the version
  that wrote it when the manifest records one, and overwritten with no
  ``.bak``. These are bytes we wrote ourselves, so keeping a copy of them is
  noise, and a needless ``.bak`` can overwrite a real one (#224) — the same
  rule the prune path follows.
* **customised** — the content matches nothing the manifest records, so the
  user edited it (or it predates the manifest). Their edits cannot be merged
  into the kit update, so the file is copied beside itself before the kit
  version is written: first to ``<name>.bak``, then — if that name is
  already occupied by a different rescue copy — to ``<name>.bak.1``,
  ``<name>.bak.2``, … (#224). If the bytes about to be backed up already
  match ``<name>.bak``, nothing new is written. The backup is reported with
  the path actually used.

Because a manifest decides which files are replaced without a backup, treat
one you did not generate the way you treat the files beside it.

``--dry-run`` prints the same report and writes nothing.

The install also prunes (#214), and pruning is gated on content, not on the
name. A file is deleted only when it still hashes to something llmwiki is
known to have written at that path. Two sources supply those digests:

* ``llmwiki.agent_kit.RETIRED_PATHS`` — retired commands and skills mapped
  to the digests of every revision the package shipped for them, which
  reaches destinations populated before any tracking existed.
* ``dest/.llmwiki-agent-kit.json`` — a manifest of the llmwiki version and
  a ``path -> sha256`` record of what this tool installed, written after a
  pass. A later install prunes any manifest path the kit no longer ships,
  so future removals need no list.

A file this tool never installed is therefore never touched, whatever it is
named: an unrecognised digest means the file stays and is reported under
``kept``, which is also what happens to a retired command the user edited.
Because only bytes we ourselves wrote are ever removed, a prune makes no
backup. Every manifest entry is validated first — an absolute path, a ``..``
segment, a path outside ``commands/``/``skills/``, or one that resolves
outside ``dest`` is ignored, as is a manifest that is missing, unreadable,
or written in a shape that carries no digests. Only files are removed,
never directories.

``--commands-as-skills`` suits an agent that offers skills, but not command
files, as slash commands (Antigravity CLI). Each ``commands/<name>.md`` is
then rendered to ``skills/<name>/SKILL.md`` and nothing lands under
``commands/``. The manifest records the choice as ``commands_as_skills``, so
a run without the flag keeps it, and ``--no-commands-as-skills`` returns to
the ``commands/`` layout. Every rule above applies to the rendered bytes, and
the files of the layout being left are pruned as paths no longer installed.

Usage::

    llmwiki install-agent-kit --dest .claude --dry-run
    llmwiki install-agent-kit --dest .claude
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from llmwiki import __version__
from llmwiki.agent_kit import COMMANDS_DIR, KIT_ROOT, RETIRED_PATHS, SKILLS_DIR

MANIFEST_NAME = ".llmwiki-agent-kit.json"

_SKIP_NAMES = {"__pycache__"}
_SKIP_SUFFIXES = {".pyc", ".pyo"}
_KIT_FOLDERS = ("commands/", "skills/")
_LAYOUT_KEY = "commands_as_skills"


def kit_files(*, commands_as_skills: bool = False) -> list[tuple[str, Path]]:
    """Return ``(dest-relative posix path, source path)`` for every kit file.

    With ``commands_as_skills`` each command maps to ``skills/<name>/SKILL.md``;
    :func:`_kit_payload` renders the bytes that belong there.
    """
    pairs: list[tuple[str, Path]] = []
    for folder, src_root in (("commands", COMMANDS_DIR), ("skills", SKILLS_DIR)):
        if not src_root.is_dir():
            continue
        for path in sorted(src_root.rglob("*")):
            if not path.is_file():
                continue
            if path.name in _SKIP_NAMES or path.suffix in _SKIP_SUFFIXES:
                continue
            if commands_as_skills and folder == "commands":
                rel = f"skills/{path.stem}/SKILL.md"
            else:
                rel = f"{folder}/{path.relative_to(src_root).as_posix()}"
            pairs.append((rel, path))
    return pairs


def _render_command_skill(name: str, body: bytes) -> bytes:
    """Return ``body`` as a skill: ``name``/``description`` frontmatter, then the body.

    The description is the first non-empty line without its heading, code and
    bold marks. A JSON string is a valid YAML double-quoted scalar.
    """
    first = next(
        (line.strip() for line in body.decode("utf-8").splitlines() if line.strip()),
        name,
    )
    description = first.lstrip("#").replace("`", "").replace("**", "").strip()
    quoted = json.dumps(description, ensure_ascii=False)
    return f"---\nname: {name}\ndescription: {quoted}\n---\n\n".encode() + body


def _kit_payload(src: Path, *, commands_as_skills: bool) -> bytes:
    """Return the bytes to install for the kit file ``src``."""
    body = src.read_bytes()
    if commands_as_skills and src.is_relative_to(COMMANDS_DIR):
        return _render_command_skill(src.stem, body)
    return body


def _bak_path(dest_file: Path) -> Path:
    return dest_file.parent / f"{dest_file.name}.bak"


def _backup_dest_file(
    dest_file: Path, payload: bytes, *, dry_run: bool
) -> tuple[Path | None, str | None, bool]:
    """Write ``payload`` (current ``dest_file`` bytes) to a backup beside it.

    Returns ``(path, error, wrote_or_would)``. The third flag is false when the
    primary ``.bak`` already holds ``payload`` — no duplicate file is
    created. When ``dry_run`` is true, ``wrote_or_would`` is still true if a
    real run would write a *new* path (including a numbered ``.bak.N``), and
    false when even a dry run would skip as duplicate. On write failure,
    ``path`` is ``None``, ``error`` is a single report line, and the flag is
    false.
    """
    bak = _bak_path(dest_file)
    if bak.is_file() and bak.read_bytes() == payload:
        return bak, None, False
    chosen = bak
    if chosen.is_file():
        n = 1
        while True:
            alt = chosen.with_name(f"{bak.name}.{n}")
            if not alt.exists():
                chosen = alt
                break
            n += 1
    if dry_run:
        return chosen, None, True
    try:
        chosen.write_bytes(payload)
    except OSError as exc:
        return None, f"{chosen}: {exc}", False
    return chosen, None, True


def digest(payload: bytes) -> str:
    """Return the sha256 hex digest of ``payload``."""
    return hashlib.sha256(payload).hexdigest()


def _file_digest(path: Path) -> str | None:
    try:
        return digest(path.read_bytes())
    except OSError:
        return None


# ─── Manifest ─────────────────────────────────────────────────────────


def manifest_path(dest: Path) -> Path:
    """Return the install manifest path for ``dest``."""
    return dest / MANIFEST_NAME


def _safe_target(rel: str, *, dest: Path) -> Path | None:
    """Return the file ``rel`` names under ``dest``, or ``None`` if unsafe.

    A path is eligible only when it is relative, free of ``..``, under
    ``commands/`` or ``skills/``, and resolves inside ``dest``.
    """
    if not isinstance(rel, str) or not rel.strip():
        return None
    if not rel.startswith(_KIT_FOLDERS):
        return None
    if rel.startswith(("/", "\\")) or PureWindowsPath(rel).is_absolute():
        return None
    pure = PurePosixPath(rel)
    if pure.is_absolute() or ".." in pure.parts:
        return None
    target = dest / pure
    try:
        resolved = target.resolve()
        root = dest.resolve()
    except (OSError, ValueError):
        return None
    if resolved == root or not resolved.is_relative_to(root):
        return None
    return target


def read_manifest(dest: Path) -> dict[str, Any] | None:
    """Return the parsed manifest under ``dest``, or ``None`` when unusable."""
    try:
        raw = manifest_path(dest).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _manifest_digests(manifest: dict[str, Any] | None) -> dict[str, str]:
    """Return the manifest's ``path -> sha256`` record.

    A manifest whose ``paths`` is not a mapping carries no digest for any
    path, so it contributes nothing and nothing it names is prunable.
    """
    entries = (manifest or {}).get("paths")
    if not isinstance(entries, dict):
        return {}
    return {
        rel: value
        for rel, value in entries.items()
        if isinstance(rel, str) and isinstance(value, str)
    }


def _manifest_version(manifest: dict[str, Any] | None) -> str | None:
    """Return the llmwiki version the manifest records, or ``None``."""
    version = (manifest or {}).get("version")
    return version if isinstance(version, str) and version.strip() else None


def _manifest_layout(manifest: dict[str, Any] | None) -> bool:
    """Return whether the manifest records the commands-as-skills layout."""
    return (manifest or {}).get(_LAYOUT_KEY) is True


def known_digests(
    *, manifest: dict[str, Any] | None, shipped: set[str]
) -> dict[str, frozenset[str]]:
    """Return ``path -> digests llmwiki wrote there`` for paths it no longer ships.

    A retired digest only describes a path the kit has stopped shipping, so
    the package list and the manifest are merged for the prune decision and
    nowhere else.
    """
    authored: dict[str, set[str]] = {}
    for rel, digests in RETIRED_PATHS.items():
        authored.setdefault(rel, set()).update(digests)
    for rel, recorded in _manifest_digests(manifest).items():
        authored.setdefault(rel, set()).add(recorded)
    return {
        rel: frozenset(digests)
        for rel, digests in authored.items()
        if rel not in shipped
    }


def stale_paths(
    *, dest: Path, shipped: set[str], manifest: dict[str, Any] | None
) -> tuple[list[str], list[str]]:
    """Return ``(prunable, kept)`` dest-relative paths.

    ``prunable`` still holds content llmwiki wrote there. ``kept`` exists on
    disk under a path the kit dropped but no longer matches any digest we
    shipped, so it is somebody else's file and stays.
    """
    prunable: list[str] = []
    kept: list[str] = []
    for rel, digests in sorted(
        known_digests(manifest=manifest, shipped=shipped).items()
    ):
        target = _safe_target(rel, dest=dest)
        if target is None or not target.is_file():
            continue
        if _file_digest(target) in digests:
            prunable.append(rel)
        else:
            kept.append(rel)
    return prunable, kept


def _write_manifest(
    dest: Path, *, installed: dict[str, str], commands_as_skills: bool
) -> str | None:
    """Record version, layout and ``path -> sha256``. Return an error, or ``None``.

    The layout key is present only for commands-as-skills.
    """
    data: dict[str, Any] = {"version": __version__}
    if commands_as_skills:
        data[_LAYOUT_KEY] = True
    data["paths"] = dict(sorted(installed.items()))
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path = manifest_path(dest)
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == payload:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
    except OSError as exc:
        return f"{path}: {exc}"
    return None


# ─── Install ──────────────────────────────────────────────────────────


def _kept_reason(rel: str, display: str) -> str:
    """Return the ``kept`` line for ``rel``, rendered at ``display``."""
    if rel in RETIRED_PATHS:
        return f"{display}: retired, but modified — left in place"
    return f"{display}: no longer installed here, but modified — left in place"


def run_install(
    *, dest: Path, dry_run: bool = False, commands_as_skills: bool | None = None
) -> dict[str, Any]:
    """Copy the packaged kit beneath ``dest`` and prune what it retired.

    ``commands_as_skills`` picks the layout; ``None`` keeps the one the
    manifest records.

    Returns a report dict. Every differing file it overwrites is listed
    under ``written`` and again under ``outdated`` (bytes llmwiki wrote
    there, replaced without a backup) or ``customised`` (bytes it did not,
    backed up first). ``changed`` is ``False`` when every destination file
    already matches the kit and there is nothing to prune (or the kit is
    empty).
    """
    dest = Path(dest).expanduser()
    manifest = read_manifest(dest)
    manifest_digests = _manifest_digests(manifest)
    installed_version = _manifest_version(manifest)
    if commands_as_skills is None:
        commands_as_skills = _manifest_layout(manifest)
    report: dict[str, Any] = {
        "dest": str(dest),
        "kit": str(KIT_ROOT),
        "dry_run": dry_run,
        "commands_as_skills": commands_as_skills,
        "written": [],
        "unchanged": [],
        "outdated": [],
        "customised": [],
        "backed_up": [],
        "pruned": [],
        "kept": [],
        "customised_backup_rel": {},
        "skipped_duplicate_backups": [],
        "errors": [],
        "changed": False,
        "installed_version": installed_version,
        "package_version": __version__,
        "attributed_versions": {},
    }
    files = kit_files(commands_as_skills=commands_as_skills)
    if not files:
        report["errors"].append(
            f"agent kit missing or empty: {KIT_ROOT} — reinstall the llm-wiki package"
        )
        return report
    counts = Counter(rel for rel, _src in files)
    clashes = sorted(rel for rel, n in counts.items() if n > 1)
    if clashes:
        report["errors"].append(
            "agent kit has a command and a skill with the same name: "
            f"{', '.join(clashes)} — nothing was installed"
        )
        return report
    if dest.exists() and not dest.is_dir():
        report["errors"].append(f"--dest is not a directory: {dest}")
        return report

    landed: dict[str, str] = {}
    for rel, src in files:
        target = dest / rel
        try:
            new_bytes = _kit_payload(src, commands_as_skills=commands_as_skills)
        except OSError as exc:
            report["errors"].append(f"{target}: {exc}")
            continue
        if target.is_file():
            try:
                existing = target.read_bytes()
            except OSError as exc:
                report["errors"].append(f"{target}: {exc}")
                continue
            if existing == new_bytes:
                report["unchanged"].append(rel)
                landed[rel] = digest(new_bytes)
                continue
            recorded = manifest_digests.get(rel)
            if recorded is not None and recorded == digest(existing):
                report["outdated"].append(rel)
            else:
                bak_path, bak_err, backup_wrote = _backup_dest_file(
                    target, existing, dry_run=dry_run
                )
                if bak_err:
                    report["errors"].append(bak_err)
                    continue
                assert bak_path is not None
                bak_rel = bak_path.relative_to(dest).as_posix()
                report["customised"].append(rel)
                report["customised_backup_rel"][rel] = bak_rel
                if backup_wrote:
                    report["backed_up"].append(bak_rel)
                else:
                    report["skipped_duplicate_backups"].append(rel)
            if installed_version and recorded is not None:
                report["attributed_versions"][rel] = installed_version
        if not dry_run:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(new_bytes)
            except OSError as exc:
                report["errors"].append(f"{target}: {exc}")
                continue
        report["written"].append(rel)
        landed[rel] = digest(new_bytes)

    shipped = {rel for rel, _src in files}
    prunable, kept = stale_paths(dest=dest, shipped=shipped, manifest=manifest)
    for rel in prunable:
        target = dest / rel
        if not dry_run:
            try:
                target.unlink()
            except OSError as exc:
                report["errors"].append(f"{target}: {exc}")
                continue
        report["pruned"].append(rel)
    report["kept"].extend(kept)

    if not dry_run:
        error = _write_manifest(
            dest, installed=landed, commands_as_skills=commands_as_skills
        )
        if error:
            report["errors"].append(error)

    report["changed"] = bool(
        report["written"] or report["backed_up"] or report["pruned"]
    )
    return report


def print_report(report: dict[str, Any]) -> None:
    """Print every path written, pruned, backed up, or kept, and a count of no-ops."""
    prefix = "[dry-run] " if report["dry_run"] else ""
    root = Path(report["dest"]).expanduser().absolute()
    saved = "will be saved to" if report["dry_run"] else "was saved to"

    def at(rel: str) -> str:
        return str(root / rel)

    def count(label: str, value: int) -> None:
        print(f"{prefix}{label + ':':<12}{value}")

    def detail(label: str, text: str) -> None:
        print(f"{prefix}  {label:<10} {text}")

    def version_note(rel: str, wording: str) -> str:
        version = report["attributed_versions"].get(rel)
        return f" ({wording} {version})" if version else ""

    print(f"{prefix}{'dest:':<12}{root}")
    if report["commands_as_skills"]:
        print(f"{prefix}{'layout:':<12}commands as skills")
    count("written", len(report["written"]))
    count("unchanged", len(report["unchanged"]))
    count("outdated", len(report["outdated"]))
    count("customised", len(report["customised"]))
    count("backed_up", len(report["backed_up"]))
    count("pruned", len(report["pruned"]))
    if report["kept"]:
        count("kept", len(report["kept"]))
    for rel in report["written"]:
        detail("wrote", at(rel))
    for rel in report["outdated"]:
        detail(
            "outdated",
            f"{at(rel)}{version_note(rel, 'installed by')} — llmwiki's own stale "
            f"copy, replaced with the current kit; no backup kept",
        )
    for rel in report["customised"]:
        bak_key = report["customised_backup_rel"].get(rel, f"{rel}.bak")
        if rel in report["skipped_duplicate_backups"]:
            rescue = (
                "your previous content is already preserved beside the file "
                f"({at(bak_key)}) — not duplicated"
            )
        else:
            rescue = f"your previous content {saved} {at(bak_key)}"
        detail(
            "customised",
            f"{at(rel)}{version_note(rel, 'patched from')} — your edits cannot be "
            f"merged into the kit update, so {rescue}",
        )
    for rel in report["pruned"]:
        detail("pruned", at(rel))
    for rel in report["kept"]:
        detail("kept", _kept_reason(rel, at(rel)))
    for rel in report["unchanged"]:
        detail("unchanged", at(rel))
    if report["errors"]:
        count("errors", len(report["errors"]))
        for err in report["errors"][:10]:
            print(f"{prefix}  ! {err}")
    if not report["changed"] and not report["errors"]:
        print(f"{prefix}nothing to write: every file already matches the kit")
