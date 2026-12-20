"""Safe, readable path segments derived from human text."""

from __future__ import annotations

import errno
import hashlib
import unicodedata
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

# Disk refused the *name* (not "already exists" / permission / disk full).
_NAME_REFUSAL_ERRNOS = frozenset({errno.EINVAL, errno.ENAMETOOLONG})

__all__ = [
    "bounded_filename",
    "ensure_under_root",
    "href_segment",
    "is_safe_segment",
    "materialize_dir",
    "materialize_file",
    "opaque_segment",
    "path_segment",
]

_ASCII_STEM_BYTES = 80
_MULTIBYTE_STEM_BYTES = 246
_MAX_COMPONENT_BYTES = 255
_SHORTEN_SEPARATOR = "--"


def _shorten_utf8(text: str, max_bytes: int) -> str:
    """Keep both ends of text without splitting a UTF-8 code point."""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text

    content_budget = max_bytes - len(_SHORTEN_SEPARATOR)
    head_budget = content_budget // 2
    tail_budget = content_budget - head_budget

    head: list[str] = []
    used = 0
    for char in text:
        size = len(char.encode("utf-8"))
        if used + size > head_budget:
            break
        head.append(char)
        used += size

    tail: list[str] = []
    used = 0
    for char in reversed(text):
        size = len(char.encode("utf-8"))
        if used + size > tail_budget:
            break
        tail.append(char)
        used += size

    return "".join(head) + _SHORTEN_SEPARATOR + "".join(reversed(tail))


def bounded_filename(prefix: str, stem: str, suffix: str, *, reserve: int = 0) -> str:
    """Fit a UTF-8 filename while reserving bytes for a longer derived extension."""
    budget = _MAX_COMPONENT_BYTES - len(suffix.encode("utf-8")) - reserve
    if len(prefix.encode("utf-8")) > budget - 8:
        prefix = _shorten_utf8(prefix, budget - 8)
    return prefix + _shorten_utf8(stem, budget - len(prefix.encode("utf-8"))) + suffix


def path_segment(text: str, *, max_bytes: int = _MAX_COMPONENT_BYTES) -> str:
    """Return one safe NFC path segment, or an empty string when unusable."""
    normalized = unicodedata.normalize("NFC", text)
    if "/" in normalized or "\\" in normalized:
        return ""

    cleaned: list[str] = []
    for char in normalized:
        category = unicodedata.category(char)
        if category.startswith("C"):
            continue
        if char in "._-" or category[0] in {"L", "M", "N"}:
            cleaned.append(char)
        elif char.isspace() or category[0] in {"P", "Z"}:
            cleaned.append("-")

    segment = "".join(cleaned)
    while "--" in segment:
        segment = segment.replace("--", "-")
    segment = segment.strip("-")
    if segment in {"", ".", ".."}:
        return ""

    has_multibyte_letter = any(
        unicodedata.category(char).startswith("L") and len(char.encode("utf-8")) > 1
        for char in segment
    )
    stem_budget = _MULTIBYTE_STEM_BYTES if has_multibyte_letter else _ASCII_STEM_BYTES
    return _shorten_utf8(segment, min(stem_budget, max_bytes))


def is_safe_segment(segment: str, *, allow_empty: bool = False) -> bool:
    """Return whether text is one NFC segment in the shared safe alphabet."""
    if not segment:
        return allow_empty
    if segment in {".", ".."} or unicodedata.normalize("NFC", segment) != segment:
        return False
    if len(segment.encode("utf-8")) > _MAX_COMPONENT_BYTES:
        return False
    return all(
        char in "._-" or unicodedata.category(char)[0] in {"L", "M", "N"}
        for char in segment
    )


def opaque_segment(text: str) -> str:
    """Return a stable ASCII fallback segment derived from NFC text."""
    normalized = unicodedata.normalize("NFC", text)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"doc-{digest[:12]}"


def href_segment(segment: str) -> str:
    """Percent-encode a logical path segment for use in an href."""
    return quote(segment, safe="._-")


def ensure_under_root(path: Path, root: Path) -> Path:
    """Resolve and return path when it is contained by root."""
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError:
        raise ValueError(f"path escapes root: {path}") from None
    return resolved_path


def _materialize_path(
    parent: Path,
    source_text: str,
    create: Callable[[Path, str], None],
    *,
    preferred_segment: str | None,
    suffix: str,
    root: Path | None,
) -> tuple[Path, bool]:
    """Create the preferred path, retrying once with a stable opaque segment."""
    preferred = preferred_segment if preferred_segment is not None else path_segment(source_text)
    if not preferred:
        raise ValueError("source text contains no usable path segment")
    containment_root = root or parent

    def candidate(segment: str) -> Path:
        return ensure_under_root(parent / f"{segment}{suffix}", containment_root)

    preferred_path = candidate(preferred)
    try:
        create(preferred_path, preferred)
    except FileExistsError:
        # Exclusive-create collision / race — not a Unicode name refusal.
        # Callers (e.g. write_raw_doc) map this to "refusing to overwrite".
        raise
    except OSError as exc:
        if getattr(exc, "errno", None) not in _NAME_REFUSAL_ERRNOS:
            raise
        fallback = opaque_segment(source_text)
        fallback_path = candidate(fallback)
        try:
            create(fallback_path, fallback)
        except FileExistsError:
            raise
        return fallback_path, True
    return preferred_path, False


def materialize_dir(
    parent: Path,
    source_text: str,
    *,
    preferred_segment: str | None = None,
    root: Path | None = None,
) -> tuple[Path, bool]:
    """Create one directory, retrying with an opaque name on filesystem refusal."""

    def create(path: Path, _segment: str) -> None:
        path.mkdir(parents=True, exist_ok=True)

    return _materialize_path(
        parent,
        source_text,
        create,
        preferred_segment=preferred_segment,
        suffix="",
        root=root,
    )


def materialize_file(
    parent: Path,
    source_text: str,
    content: str | Callable[[str], str],
    *,
    preferred_segment: str | None = None,
    suffix: str = "",
    root: Path | None = None,
    encoding: str = "utf-8",
) -> tuple[Path, bool]:
    """Exclusively create one file, retrying with an opaque name on refusal."""

    def create(path: Path, segment: str) -> None:
        text = content(segment) if callable(content) else content
        with path.open("x", encoding=encoding) as file:
            file.write(text)

    return _materialize_path(
        parent,
        source_text,
        create,
        preferred_segment=preferred_segment,
        suffix=suffix,
        root=root,
    )
