"""Reuse parsed Cursor usage sources within one sync."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import cast

type _FileVersion = tuple[int, int, int, int, int]
type _CacheKey = tuple[Path, Callable[[str], object]]
type _ReadCache = dict[_CacheKey, tuple[_FileVersion, object]]

_READ_CACHE: ContextVar[_ReadCache | None] = ContextVar("cursor_usage_read_cache", default=None)


@contextmanager
def cursor_usage_read_scope() -> Iterator[None]:
    """Start a fresh cache, releasing its data even when sync exits early."""
    token = _READ_CACHE.set({})
    try:
        yield
    finally:
        _READ_CACHE.reset(token)


def cursor_usage_read_scope_active() -> bool:
    return _READ_CACHE.get() is not None


def _file_version(path: Path) -> _FileVersion | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def read_cursor_usage[T](
    path: Path,
    parse: Callable[[str], T],
    *,
    empty: Callable[[], T],
    reuse: bool = True,
) -> T:
    """Share successfully read data for stable files during sync."""
    cache = _READ_CACHE.get() if reuse else None
    version = None
    if cache is not None:
        path = path.absolute()
        key = (path, parse)
        version = _file_version(path)
        previous = cache.get(key)
        if previous is not None:
            if previous[0] == version:
                return cast(T, previous[1])
            del cache[key]

    if not path.is_file():
        return empty()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        # A later lookup can retry even when the file version is unchanged.
        return empty()
    data = parse(text)
    # A write overlapping the parse must not pin its result to a version.
    if cache is not None and version is not None and version == _file_version(path):
        cache[(path, parse)] = (version, data)
    return data
