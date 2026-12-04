"""Path-name contracts for native-script document names.

# @spec: 383-native-script-paths
"""

import errno
from pathlib import Path

import pytest

from llmwiki.path_names import (
    ensure_under_root,
    href_segment,
    is_safe_segment,
    materialize_dir,
    materialize_file,
    opaque_segment,
    path_segment,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Հայերեն վերնագիր", "Հայերեն-վերնագիր"),
        ("中文 标题", "中文-标题"),
        ("Русский заголовок", "Русский-заголовок"),
        ("café style", "café-style"),
    ],
)
def test_path_segment_retains_unicode_letters(text: str, expected: str) -> None:
    """Readable letters from native scripts and accented Latin survive cleanup."""
    assert path_segment(text) == expected


@pytest.mark.parametrize("text", ["", " \0\t", ".", "..", "../escape", r"..\escape"])
def test_path_segment_rejects_empty_and_traversal_names(text: str) -> None:
    """Empty, special, and separator-bearing segments cannot express traversal."""
    assert path_segment(text) == ""


def test_path_segment_folds_punctuation_and_normalizes_to_nfc() -> None:
    """Punctuation becomes one separator and decomposed text becomes NFC."""
    assert path_segment("  cafe\u0301, — notes!  ") == "café-notes"


@pytest.mark.parametrize("segment", ["Հայերեն", "中文-标题", "café_style", ".native"])
def test_is_safe_segment_accepts_canonical_native_names(segment: str) -> None:
    assert is_safe_segment(segment)


@pytest.mark.parametrize("segment", ["", ".", "..", "../escape", "foo bar", "emoji🦀"])
def test_is_safe_segment_rejects_noncanonical_or_unsafe_names(segment: str) -> None:
    assert not is_safe_segment(segment)


def test_is_safe_segment_accepts_max_length_native_stem_with_extension() -> None:
    stem = path_segment("ա" * 200)

    assert len(stem.encode("utf-8")) == 246
    assert is_safe_segment(f"{stem}.md")


def test_path_segment_shortens_latin_with_head_and_tail() -> None:
    """Long ASCII stems preserve both ends within the 80-byte limit."""
    text = "a" * 50 + "z" * 50

    segment = path_segment(text)

    assert segment == "a" * 39 + "--" + "z" * 39
    assert len(segment.encode("utf-8")) == 80


def test_path_segment_shortens_multibyte_text_with_head_and_tail() -> None:
    """Long native-script stems preserve both ends within the 246-byte limit."""
    text = "ա" * 100 + "բ" * 100

    segment = path_segment(text)

    assert segment == "ա" * 61 + "--" + "բ" * 61
    assert len(segment.encode("utf-8")) == 246


def test_opaque_segment_is_stable_over_nfc_equivalents() -> None:
    """Opaque fallback names hash normalized text into a stable ASCII segment."""
    assert opaque_segment("café") == "doc-850f7dc43910"
    assert opaque_segment("cafe\u0301") == "doc-850f7dc43910"


def test_href_segment_quotes_native_script_and_keeps_safe_punctuation() -> None:
    """Href segments percent-encode Unicode while retaining path-safe punctuation."""
    assert href_segment("Հայ_էջ.md") == "%D5%80%D5%A1%D5%B5_%D5%A7%D5%BB.md"


def test_ensure_under_root_returns_resolved_contained_path(tmp_path: Path) -> None:
    """Contained paths are returned in resolved form."""
    root = tmp_path / "docs"
    root.mkdir()

    assert ensure_under_root(root / "Հայերեն.md", root) == (root / "Հայերեն.md").resolve()


def test_ensure_under_root_rejects_escape(tmp_path: Path) -> None:
    """Resolved paths outside the allowed root raise a clear containment error."""
    root = tmp_path / "docs"
    root.mkdir()

    with pytest.raises(ValueError, match="escapes root"):
        ensure_under_root(root / ".." / "outside.md", root)


def test_materialize_dir_retries_with_opaque_segment_on_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A filesystem name refusal (EINVAL) retries once with the stable ASCII fallback."""
    original_mkdir = Path.mkdir

    def refusing_mkdir(path: Path, *args, **kwargs) -> None:
        if path.name == "Հայերեն":
            raise OSError(errno.EINVAL, "filesystem rejected preferred name", str(path))
        original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", refusing_mkdir)

    path, used_fallback = materialize_dir(tmp_path, "Հայերեն")

    assert path == tmp_path / opaque_segment("Հայերեն")
    assert path.is_dir()
    assert used_fallback is True


def test_materialize_file_retries_with_opaque_segment_on_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """File content is written under the opaque name after preferred-name refusal."""
    original_open = Path.open

    def refusing_open(path: Path, *args, **kwargs):
        if path.name == "Հայերեն.md":
            raise OSError(errno.EINVAL, "filesystem rejected preferred name", str(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refusing_open)

    path, used_fallback = materialize_file(tmp_path, "Հայերեն", "body", suffix=".md")

    assert path == tmp_path / f"{opaque_segment('Հայերեն')}.md"
    assert path.read_text(encoding="utf-8") == "body"
    assert used_fallback is True


def test_materialize_file_file_exists_does_not_fallback(tmp_path: Path) -> None:
    """Exclusive-create collision must not mint a doc-* sibling (raw immutability)."""
    preferred = path_segment("hello")
    existing = tmp_path / f"{preferred}.md"
    existing.write_text("already here", encoding="utf-8")

    with pytest.raises(FileExistsError):
        materialize_file(tmp_path, "hello", "body", preferred_segment=preferred, suffix=".md")

    assert existing.read_text(encoding="utf-8") == "already here"
    assert not (tmp_path / f"{opaque_segment('hello')}.md").exists()
