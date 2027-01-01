"""Synthesis pipeline — orchestrates auto-ingest from raw → wiki (v0.5 · #36).

The main entry point is `synthesize_new_sessions()` which:

1. Scans `raw/sessions/` for markdown files
2. Compares against an mtime state file to find NEW files since the last run
3. For each new file, calls the configured synthesizer backend to produce
   a wiki source page
4. Writes `wiki/sources/<slug>.md` with proper frontmatter
5. Updates the mtime state file so re-runs are a no-op
6. Appends to `wiki/log.md`

Idempotency: the pipeline uses `.llmwiki-synth-state.json` (same pattern
as the converter's `.llmwiki-state.json`) to track which files have been
synthesized. Re-running on an unchanged tree is a sub-second no-op.
"""

from __future__ import annotations

import glob
import logging
import re
import sys
import threading
from collections.abc import Mapping
from concurrent.futures import (
    CancelledError,
    Future,
    ThreadPoolExecutor,
    as_completed,
)
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llmwiki import REPO_ROOT

# #py-m1 (#587) / #arch-h5 (#610): import directly from _frontmatter
# instead of via build.py. The build module pulls in 145+ transitive
# imports; the parser sits cleanly in _frontmatter.py with no deps.
from llmwiki._frontmatter import (
    format_inline_list,
    is_empty_session,
    is_headless,
    is_subagent,
    parse_frontmatter,
)
from llmwiki.agent_label import detect_agent_label
from llmwiki.candidates import apply_review_summary_to_pipeline
from llmwiki.config_schedule import _load_sessions_config, resolve_vault_dir
from llmwiki.contradictions import (
    NOT_CHECKED_SENTENCE,
    is_not_checked_sentence,
    section_span,
)
from llmwiki.doc_chunking import chunk_markdown_by_sections, doc_size_error
from llmwiki.path_names import path_segment
from llmwiki.reindex import reindex_wiki
from llmwiki.source_topics import source_page_needs_topics_rewrite
from llmwiki.state_store import mtime_from_state, mtime_to_iso
from llmwiki.state_store import read_state as _read_unified_state
from llmwiki.state_store import resolve_state_file as _resolve_state_file
from llmwiki.state_store import update_state as _update_unified_state
from llmwiki.synth.base import (
    BackendConfigurationError,
    BackendUsageLimitError,
    BaseSynthesizer,
    DummySynthesizer,
)
from llmwiki.synth.claude_cli import ClaudeCLISynthesizer, load_claude_config
from llmwiki.synth.cursor_cli import CursorCLISynthesizer, load_cursor_cli_config
from llmwiki.synth.estimate import synthesize_estimate_report
from llmwiki.synth.ollama import OllamaSynthesizer, load_ollama_config
from llmwiki.synth.openai_compatible import OpenAICompatibleSynthesizer
from llmwiki.synth.reporting import print_synth_run_start
from llmwiki.synth.stitch import stitch_chunk_bodies
from llmwiki.tags import TagEntry, near_duplicate_tags
from llmwiki.topic_kinds import build_kind_map
from llmwiki.topics import build_topic_graph
from llmwiki.topics_consolidate import load_cache, prepare_known_names

# Same matcher every other link consumer uses, so "a link" means the same thing
# to the de-duplicator and to the thing that consumes the links.
from llmwiki.wikilinks import WIKILINK_RE


def _normalise_slug(raw: str) -> str:
    """Return one shared safe path segment. Preserves case and Unicode.

    Examples:
      ``"00 - Master Framework Index"`` → ``"00-Master-Framework-Index"``
      ``"weird:chars<here>"``            → ``"weird-chars-here"``
    """
    if not raw:
        return "unknown"
    # Defensive: callers occasionally pass non-strings (e.g. a YAML-parsed
    # numeric slug). Never raise from a slug normaliser.
    if not isinstance(raw, str):
        raw = str(raw)
    return path_segment(raw) or "unknown"


# Machine-generated filler pages: the dummy backend's canned body and the
# agent-delegate pending sentinel. Real synthesized pages contain neither.
_STUB_MARKERS = ("<!-- llmwiki-pending:", "Auto-synthesized from session")


def _is_stub_page(text: str) -> bool:
    """True when a page body is machine-generated filler (dummy stub or
    pending sentinel) rather than real synthesis output."""
    return any(marker in text for marker in _STUB_MARKERS)


def synth_page_filename(meta: Mapping[str, Any], fallback_stem: str) -> str:
    """Filename stem (no extension) of the wiki source page for a raw file.

    Single slug scheme for the whole pipeline: the estimate report, the
    stub detector, the writer and ``migrate source-page-paths`` all resolve a
    raw file to the same ``wiki/sources/<project>/<filename>.md`` target. The
    frontmatter reader keeps ``slug:`` as written; a slug set by other code
    as a non-string is used as its text.
    """
    slug = _normalise_slug(str(meta.get("slug", fallback_stem)))
    date = str(meta.get("date", "")).strip()
    stem = f"{date}-{slug}" if date else slug
    return path_segment(stem) or "unknown"


#: Separator between a doc's page filename and its chunk number.
PART_PAGE_SEP = "--part-"


def part_page_name(filename: str, idx: int) -> str:
    """Filename stem of chunk ``idx`` (1-based) of an oversized doc's pages."""
    return f"{filename}{PART_PAGE_SEP}{idx:02d}"


#: Prefix that namespaces a document's synth-state key, keeping doc rels from
#: colliding with the session rels an older state file already holds.
DOCS_REL_PREFIX = "docs::"


def raw_source_key(rel: str, *, is_doc: bool) -> str:
    """Vault-relative ``raw/`` path that the synth item ``rel`` stands for.

    One derivation for both consumers, so the key the dedup guard matches
    against and the ``source_file:`` a synthesized page claims always name the
    same file (#307). Separators are normalised to ``/`` because the claim is
    read back as a vault-relative URL, not a local path.
    """
    stem = rel.removeprefix(DOCS_REL_PREFIX) if is_doc else rel
    root = "raw/docs/" if is_doc else "raw/sessions/"
    return root + stem.replace("\\", "/")


def split_part_page(stem: str) -> tuple[str, str]:
    """Split a page stem into ``(filename, part suffix)``.

    The suffix is ``""`` for a page that is not a doc chunk, so
    ``base + suffix == stem`` always holds.
    """
    base, sep, number = stem.rpartition(PART_PAGE_SEP)
    if sep and base and number.isdigit():
        return base, sep + number
    return stem, ""


def page_is_stub(page_path: Path) -> bool:
    """True when ``page_path`` exists and its body is machine-generated filler.

    A stub page holds a slot in ``wiki/sources/`` without carrying any
    synthesis, so backlog discovery counts its source as UNSYNTHESIZED (#24).

    A page that cannot be read or decoded cannot be shown to be filler, so it
    is not one — and it must not take down the run that walks past it.
    """
    try:
        text = Path(page_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    _meta, body = parse_frontmatter(text)
    return _is_stub_page(body)


def page_needs_topics_rewrite(page_path: Path) -> bool:
    """True when ``page_path`` exists and needs the #147 topic-bullet shape.

    Used by the synth skip loop so a Connections-only page is re-synthesized
    in place even when state mtime says the source is done. Unreadable paths
    are treated as not needing rewrite (same OSError swallow as other probes).
    """
    try:
        text = Path(page_path).read_text(encoding="utf-8")
    except OSError:
        return False
    return source_page_needs_topics_rewrite(text)


def source_page_paths(
    out_dir: Path, filename: str, *, is_doc: bool
) -> list[Path]:
    """Every page on disk that ``filename`` synthesizes into, under ``out_dir``.

    An oversized doc is written as ``<filename>--part-NN.md`` chunks rather
    than one page, and the parts are complementary: each holds a slice of the
    doc and none stands for the whole. The parts are found by looking at what
    is on disk, not by re-deriving them from the doc body, so they are found
    whatever chunk size wrote them (#24). Sessions are never chunked.
    """
    paths: list[Path] = []
    single = out_dir / f"{filename}.md"
    if single.is_file():
        paths.append(single)
    if is_doc:
        paths.extend(
            sorted(out_dir.glob(f"{glob.escape(filename)}{PART_PAGE_SEP}*.md"))
        )
    return paths


def source_pages_for_backlog(
    out_dir: Path, filename: str, *, is_doc: bool
) -> list[Path]:
    """The pages that decide whether ``filename`` is still pending (#311).

    A document now synthesizes into ONE page, so a real canonical
    ``<filename>.md`` stands for the whole document and supersedes any legacy
    ``--part-NN`` siblings an older release left beside it — synth never
    deletes those (``migrate`` does), and their stub parts must not keep the
    document in the backlog forever. Without a real canonical page every page
    from :func:`source_page_paths` counts, so a pre-migrate vault with
    only legacy parts is still read correctly.
    """
    paths = source_page_paths(out_dir, filename, is_doc=is_doc)
    single = out_dir / f"{filename}.md"
    if is_doc and single in paths and not page_is_stub(single):
        return [single]
    return paths


def source_synth_is_done(
    rel: str,
    state: Mapping[str, float],
    mtime: float,
    *,
    force: bool = False,
    page_is_pending: bool = False,
) -> bool:
    """True when a synth run should skip ``rel`` as already synthesized (#163).

    Shared by the real ``synthesize_new_sessions`` skip loop and
    ``synthesize_estimate_report`` so ``--estimate`` prices the same set a
    non-force run would process. Requires a fresh-enough state mtime entry;
    pages on disk alone do not count as done. The ``1e-6`` tolerance matches
    float mtime round-trips through the state file.
    """
    return (
        rel in state
        and (state[rel] + 1e-6) >= mtime
        and not force
        and not page_is_pending
    )


def resolve_backend(
    cfg: dict[str, Any] | None = None,
) -> BaseSynthesizer:
    """Pick a synthesizer backend from ``cfg["synthesis"]["backend"]``.

    Supported values:
      - ``"dummy"`` (default) — canned offline backend for previews/tests
      - ``"ollama"`` — local Ollama HTTP backend (#35)
      - ``"claude"`` — synchronous ``claude -p`` CLI calls (#16).
        Nested ``synthesis.claude`` (flat ``claude_*`` fallback).
      - ``"openai_compatible"`` — non-streaming HTTP Chat Completions.
      - ``"cursor_cli"`` — Cursor Agent CLI (#230). Nested
        ``synthesis.cursor_cli`` only; binary from ``$PATH``.

    Unknown values fall back to the dummy backend with a warning so a
    typo in config.json doesn't crash sync.
    """
    synth_cfg = (cfg or {}).get("synthesis", {}) or {}
    name = (synth_cfg.get("backend") or "dummy").strip().lower()

    if name == "openai_compatible":
        return OpenAICompatibleSynthesizer(cfg)

    if name == "ollama":
        return OllamaSynthesizer(config=load_ollama_config(cfg))

    if name == "claude":
        # Nested ``synthesis.claude`` (or legacy flat ``claude_*``). Deliberately
        # NOT the shared flat ``timeout`` key — that belongs to the Ollama
        # block (see :func:`load_claude_config`).
        claude_cfg = load_claude_config(cfg)
        return ClaudeCLISynthesizer(
            claude_path=claude_cfg.path,
            model=claude_cfg.model,
            timeout=claude_cfg.timeout,
            lean=claude_cfg.lean,
            effort=claude_cfg.effort,
            body_budget=claude_cfg.body_budget,
        )

    if name == "cursor_cli":
        cursor_cfg = load_cursor_cli_config(cfg)
        return CursorCLISynthesizer(
            model=cursor_cfg.model,
            timeout=cursor_cfg.timeout,
            body_budget=cursor_cfg.body_budget,
        )

    if name != "dummy":
        logging.getLogger(__name__).warning(
            "Unknown synthesis.backend %r — falling back to dummy", name
        )
    return DummySynthesizer()

# #30: valid values for filters.include_subagents. "only-raw" (default) keeps
# subagent transcripts in raw/ but skips them in synthesize/queue backlog;
# "all" synthesizes them like any session; "off" never converts them (handled
# at sync time in convert.py). Kept here next to the synth policy that reads it.
INCLUDE_SUBAGENTS_MODES = ("all", "only-raw", "off")
DEFAULT_INCLUDE_SUBAGENTS = "only-raw"


def resolve_include_subagents(cfg: dict[str, Any] | None = None) -> str:
    """Normalize ``cfg["filters"]["include_subagents"]`` to a valid mode (#30).

    Unknown/typo values fall back to the shipped default ``only-raw`` rather
    than crashing sync/synthesize — mirroring ``resolve_backend``'s
    tolerance of a bad ``synthesis.backend``.
    """
    filters = (cfg or {}).get("filters", {}) or {}
    raw = str(filters.get("include_subagents", DEFAULT_INCLUDE_SUBAGENTS)).strip().lower()
    return raw if raw in INCLUDE_SUBAGENTS_MODES else DEFAULT_INCLUDE_SUBAGENTS


# #8 follow-up: `filters.exclude_headless` used to act only at ingest, so a
# headless session already in raw/ (converted before the filter shipped, or
# with the filter off) stayed in the synthesis backlog forever. That is the
# expensive half of the feedback loop: synthesis shells out to an agent CLI,
# that run is logged as a session, and the next synthesis pays to summarize
# the wiki's own output. The setting now also governs the backlog, so it
# means what it says — headless runs are never wiki material.
DEFAULT_EXCLUDE_HEADLESS = True
DEFAULT_EXCLUDE_EMPTY = True


def resolve_exclude_headless(cfg: dict[str, Any] | None = None) -> bool:
    """Read ``cfg["filters"]["exclude_headless"]`` (default True).

    Same key the converter reads, so one setting covers ingest and backlog
    and the two can never disagree.
    """
    filters = (cfg or {}).get("filters", {}) or {}
    raw = filters.get("exclude_headless", DEFAULT_EXCLUDE_HEADLESS)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() not in ("false", "no", "0", "off")
    return DEFAULT_EXCLUDE_HEADLESS


def resolve_exclude_empty(cfg: dict[str, Any] | None = None) -> bool:
    """Read ``cfg["filters"]["exclude_empty"]`` (default True) (#188)."""
    filters = (cfg or {}).get("filters", {}) or {}
    raw = filters.get("exclude_empty", DEFAULT_EXCLUDE_EMPTY)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() not in ("false", "no", "0", "off")
    return DEFAULT_EXCLUDE_EMPTY


# #355: placeholder / no-usage sessions must not inflate Tokens coverage ``known``.
DEFAULT_EXCLUDE_NON_USAGE_FROM_TOKEN_COVERAGE = True


def resolve_exclude_non_usage_from_token_coverage(cfg: dict[str, Any] | None = None) -> bool:
    """Read ``filters.exclude_non_usage_from_token_coverage`` (default True).

    When true, synthetic model placeholders and sessions with ``tool_calls: 0``
    and no measured token usage are omitted from Analytics Tokens ``known``.
    """
    filters = (cfg or {}).get("filters", {}) or {}
    raw = filters.get(
        "exclude_non_usage_from_token_coverage",
        DEFAULT_EXCLUDE_NON_USAGE_FROM_TOKEN_COVERAGE,
    )
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() not in ("false", "no", "0", "off")
    return DEFAULT_EXCLUDE_NON_USAGE_FROM_TOKEN_COVERAGE


# #118: how many source pages are synthesized at once. The number bounds
# concurrent `claude -p` subprocesses, so it is capped — an unbounded value
# on a large backlog would fork one process per worker.
DEFAULT_SYNTH_CONCURRENCY = 2
MAX_SYNTH_CONCURRENCY = 16


def resolve_synth_concurrency(cfg: dict[str, Any] | None = None) -> int:
    """Read ``cfg["synthesis"]["concurrency"]`` (default 2, max 16) (#118).

    Missing, non-integer, boolean, or sub-1 values fall back to the default
    with a warning and values above the cap are clamped to it, rather than
    crashing an automated sync/synth on one typo in config.json — the same
    tolerance ``resolve_backend`` gives a bad ``synthesis.backend``.
    """
    synth_cfg = (cfg or {}).get("synthesis", {}) or {}
    if "concurrency" not in synth_cfg:
        return DEFAULT_SYNTH_CONCURRENCY
    raw = synth_cfg.get("concurrency")
    logger = logging.getLogger(__name__)
    # bool is an int subclass: True would otherwise resolve to 1 worker.
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        logger.warning(
            "Invalid synthesis.concurrency %r — must be an integer in "
            "1..%d; falling back to %d",
            raw,
            MAX_SYNTH_CONCURRENCY,
            DEFAULT_SYNTH_CONCURRENCY,
        )
        return DEFAULT_SYNTH_CONCURRENCY
    if raw > MAX_SYNTH_CONCURRENCY:
        logger.warning(
            "synthesis.concurrency %d exceeds the maximum of %d — clamping",
            raw,
            MAX_SYNTH_CONCURRENCY,
        )
        return MAX_SYNTH_CONCURRENCY
    return raw


RAW_SESSIONS = REPO_ROOT / "raw" / "sessions"
# #1: manually-added documents (kbbuilder `wikiAddDocument`) land here.
# Synthesis distils these alongside session transcripts.
RAW_DOCS = REPO_ROOT / "raw" / "docs"
WIKI_SOURCES = REPO_ROOT / "wiki" / "sources"
#: Wiki log filename, and the prefix of the yearly archives it rolls into.
LOG_FILENAME = "log.md"
LOG_ARCHIVE_PREFIX = "log-archive-"
WIKI_LOG = REPO_ROOT / "wiki" / LOG_FILENAME

PROMPT_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "source_page.md"
# #308: stored documents (raw/docs/) get their own input contract — a
# document plus provenance, not a conversation transcript.
DOCUMENT_PROMPT_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "document_page.md"

# Allow user override of the prompt templates: if
# `wiki/prompts/source_page.md` (sessions) or `wiki/prompts/document_page.md`
# (documents) exists, use it instead of the built-in one. This lets users
# customize the synthesis prompt without forking the codebase.
USER_PROMPT_OVERRIDE = REPO_ROOT / "wiki" / "prompts" / "source_page.md"
USER_DOCUMENT_PROMPT_OVERRIDE = REPO_ROOT / "wiki" / "prompts" / "document_page.md"

PROMPT_KINDS = ("session", "document")


def _load_prompt_template(kind: str = "session") -> str:
    """Load the synthesis prompt template for ``kind``. User override wins.

    Each kind falls back to its own packaged prompt, never to the other
    kind's override: a vault that customised only ``source_page.md`` still
    synthesizes documents with the document contract.
    """
    if kind == "document":
        legacy, packaged = USER_DOCUMENT_PROMPT_OVERRIDE, DOCUMENT_PROMPT_TEMPLATE_PATH
    elif kind == "session":
        legacy, packaged = USER_PROMPT_OVERRIDE, PROMPT_TEMPLATE_PATH
    else:
        raise ValueError(f"unknown prompt kind {kind!r}; expected one of {PROMPT_KINDS}")
    override = resolve_vault_dir(None, legacy, "wiki", "prompts", packaged.name)
    if override.is_file():
        return override.read_text(encoding="utf-8")
    return packaged.read_text(encoding="utf-8")


# How many top topics to surface as the reuse vocabulary in the prompt.
#
# The vocabulary is byte-identical for every page of a run, so backends put
# it in the cached half of the prompt (see base.split_prompt_template) and
# it is billed once per run rather than once per page. That makes breadth
# cheap: a topic that is missing from this list gets re-coined under a new
# spelling, which fragments the graph and the backlink index — the failure
# this list exists to prevent. Raised 80 -> 200 once caching made the extra
# entries cost ~0.1x on every page after the first.
_VOCAB_LIMIT = 200


def _vocab_attr(value: str) -> str:
    """Sanitize a value for an XML attribute (strip quotes/braces/newlines)."""
    return value.replace('"', "").replace("{", "").replace("}", "").replace("\n", " ").strip()


def _inject_vocabulary(template: str, wiki_dir: Path, *, limit: int = _VOCAB_LIMIT) -> str:
    """Substitute ``{vocabulary}`` with the canonical topics as lean ``<topic>``
    entries for the *regular* per-session synth.

    Regular synth needs just enough to pick the RIGHT topic, not to merge
    spellings (that's job 1 ``prepare_known_names``) — so each entry carries
    ``name`` + optional ``kind`` (cache first, else unique page/pending filing)
    + ``desc`` (a one-line description, present once the known-names cache
    exists) + ``with`` (co-occurring topics, for disambiguation). No ``aka``
    noise. All derived from the corpus + cache — no LLM call here.
    The ``consolidate-topics`` CLI is retired (#147).

    No-op (placeholder removed) when the template lacks the marker or the wiki
    has no topics yet. Attribute values are quote/brace-free so backends'
    ``{body}``/``{meta}`` rendering downstream is unaffected.
    """
    if "{vocabulary}" not in template:
        return template
    try:

        graph = build_topic_graph(wiki_dir)
    except Exception:
        graph = None
    nodes = (graph or {}).get("nodes") or []
    if not nodes:
        return template.replace("{vocabulary}", "  <!-- none yet — this is an early session -->")

    cache = load_cache(wiki_dir)
    kinds = (cache or {}).get("kinds") or {}
    alias_map = (cache or {}).get("alias_map") or {}
    kind_map, _ = build_kind_map(wiki_dir)

    # Top co-occurring topics per node, for the `with` attribute.
    related: dict[str, list[tuple[int, str]]] = {}
    for e in (graph.get("edges") or []):
        related.setdefault(e["source"], []).append((e["weight"], e["target"]))
        related.setdefault(e["target"], []).append((e["weight"], e["source"]))

    lines = []
    for n in nodes[:limit]:
        name = _vocab_attr(str(n["id"]))
        if not name:
            continue
        attrs = f'name="{name}"'
        canon = alias_map.get(name.lower())
        kind = kinds.get(canon) if canon is not None else None
        if not kind:
            kind = kind_map.get(name.casefold())
        if kind:
            attrs += f' kind="{_vocab_attr(kind)}"'
        desc = _vocab_attr(str(n.get("description", "")))
        if desc:
            attrs += f' desc="{desc}"'
        rel = sorted(related.get(n["id"], []), reverse=True)[:3]
        rel_names = ", ".join(_vocab_attr(r[1]) for r in rel if _vocab_attr(r[1]))
        if rel_names:
            attrs += f' with="{rel_names}"'
        lines.append(f"  <topic {attrs} />")
    return template.replace("{vocabulary}", "\n".join(lines))


def _load_state(state_file: Path | None = None) -> dict[str, float]:
    """Load the mtime state file. Returns {relative_path: mtime}.

    #sec-16 (#560): validate the schema before trusting it. A
    corrupted or hand-edited state file used to be returned verbatim,
    which then crashed every downstream consumer that expected
    `{str: float}`. Now: must be a dict, every value must be int/float,
    every key must be str. Anything else → reset to empty so synthesis
    re-runs from scratch (worst case: extra work, never wrong work).
    """
    target = _resolve_state_file(state_file)
    raw = _read_unified_state(target).get("synth", {}).get("files", {})
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        if not isinstance(k, str):
            continue
        parsed = mtime_from_state(v)
        if parsed is not None:
            out[k] = parsed
        # Other shapes silently dropped — caller treats as "needs synth"
    return out


def _save_state(state: dict[str, float], state_file: Path | None = None) -> None:
    """Persist synth mtimes into unified state.

    ``state`` is the full in-memory map for this run (loaded then updated).
    Values are written as ISO-8601 strings. Keys present in ``state`` are
    upserted; keys absent from ``state`` are left untouched so a partial
    accidental write cannot wipe the rest of the vault's synth map.
    """
    target = _resolve_state_file(state_file)
    def _mut(s: dict[str, Any]) -> dict[str, Any]:
        synth = s.setdefault("synth", {})
        files = dict(synth.get("files") or {}) if isinstance(synth.get("files"), dict) else {}
        for k, v in state.items():
            if not isinstance(k, str):
                continue
            files[k] = mtime_to_iso(v)
        synth["files"] = files
        return s
    _update_unified_state(_mut, target)


def _tags_contain(meta: dict[str, Any], needle: str) -> bool:
    """True when frontmatter ``tags`` contains ``needle`` (case-insensitive)."""
    tags = meta.get("tags", [])
    if isinstance(tags, str):
        return needle.lower() in tags.lower()
    if isinstance(tags, list):
        return any(needle.lower() == str(t).strip().lower() for t in tags)
    return False


def scan_wiki_sources_disk(
    wiki_sources_dir: Path | None = None,
    *,
    agent_by_source: Mapping[str, tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """One walk of ``wiki/sources/``: matching keys + on-disk file category counts.

    Counts every ``.md`` file except ``_``-prefixed names (folder context stubs).
    Categories are exclusive per file:

    * **stubs** — body is machine-generated filler (#24)
    * **sessions** — non-stub with ``source_file`` under ``raw/sessions/``
    * **docs** — non-stub with ``source_file`` under ``raw/docs/`` or ``raw-doc`` in tags
    * **other** — remaining non-stub pages

    Session pages are attributed per agent via ``agent_by_source`` (keyed by
    ``source_file``, e.g. ``raw/sessions/…`` → ``(label, css)`` from the raw
    session). Synth pages do not carry ``agent:``, so page frontmatter alone
    mis-buckets Cursor/OpenClaw when the model name looks like Claude. When
    a page's ``source_file`` has no raw match (orphaned), fall back to
    ``detect_agent_label`` on the page meta.

    Matching keys still come from ``source_file`` claims (stubs already exclude
    reals when the same key appears on both). File totals are **file counts**,
    not unique ``source_file`` keys.
    """
    roots = resolve_vault_dir(wiki_sources_dir, WIKI_SOURCES, "wiki", "sources")
    real: set[str] = set()
    stub_keys: set[str] = set()
    files_by_agent: dict[str, dict[str, Any]] = {}
    files_stubs = 0
    files_sessions = 0
    files_docs = 0
    files_other = 0
    files_total = 0
    if not roots.is_dir():
        return {
            "real_keys": real,
            "stub_keys": stub_keys,
            "files_total": 0,
            "files_stubs": 0,
            "files_sessions": 0,
            "files_docs": 0,
            "files_other": 0,
            "files_by_agent": files_by_agent,
        }
    for p in roots.rglob("*.md"):
        if p.name.startswith("_"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        files_total += 1
        meta, body = parse_frontmatter(text)
        if not isinstance(meta, dict):
            meta = {}
        src = str(meta.get("source_file", "")).strip()
        is_stub = _is_stub_page(body)
        if src:
            (stub_keys if is_stub else real).add(src)
        if is_stub:
            files_stubs += 1
            continue
        src_norm = src.replace("\\", "/")
        if src_norm.startswith("raw/sessions/"):
            joined = None
            if agent_by_source:
                joined = agent_by_source.get(src_norm) or agent_by_source.get(src)
            if joined is not None:
                label, css = joined
            else:
                label, css = detect_agent_label(meta)
            bucket = files_by_agent.get(label)
            if bucket is None:
                bucket = {"count": 0, "css": css}
                files_by_agent[label] = bucket
            bucket["count"] += 1
            files_sessions += 1
        elif src_norm.startswith("raw/docs/") or _tags_contain(meta, "raw-doc"):
            files_docs += 1
        else:
            files_other += 1
    # Re-synthesis can file the real page under a different name than the stub
    # it replaces, leaving both on disk claiming the same source. One real page
    # is enough for that source to be synthesized; the stale stub is the lint
    # rule's business, not the backlog's.
    return {
        "real_keys": real,
        "stub_keys": stub_keys - real,
        "files_total": files_total,
        "files_stubs": files_stubs,
        "files_sessions": files_sessions,
        "files_docs": files_docs,
        "files_other": files_other,
        "files_by_agent": files_by_agent,
    }


def _scan_source_page_keys(wiki_sources_dir: Path | None = None) -> tuple[set[str], set[str]]:
    """``source_file`` keys claimed by wiki/sources pages, split real vs stub."""
    scan = scan_wiki_sources_disk(wiki_sources_dir)
    return set(scan["real_keys"]), set(scan["stub_keys"])


def discover_synth_source_keys(wiki_sources_dir: Path | None = None) -> set[str]:
    """Return ``source_file`` keys already synthesized into wiki/sources pages.

    Stub pages (dummy-backend filler, agent-delegate pending sentinels) carry
    a ``source_file`` key but no synthesis, so they are excluded — their source
    still counts as backlog (#24).
    """
    real, _stub = _scan_source_page_keys(wiki_sources_dir)
    return real


def discover_stub_source_keys(wiki_sources_dir: Path | None = None) -> set[str]:
    """Return ``source_file`` keys whose wiki/sources page is a stub (#24).

    A page states which raw file it stands for in its ``source_file``
    frontmatter, so a stub is tied to its source by that claim rather than by
    re-deriving the page's filename from the raw file. Pages written by an
    older release — a migrated vault — sit under that release's slug scheme,
    where a derived filename does not find them.
    """
    _real, stub = _scan_source_page_keys(wiki_sources_dir)
    return stub


def discover_unsynth_session_rels(
    *,
    raw_dir: Path | None = None,
    wiki_sources_dir: Path | None = None,
    state_file: Path | None = None,
    include_subagents: str | None = None,
    exclude_headless: bool | None = None,
    exclude_empty: bool | None = None,
) -> set[str]:
    """Session rel-paths that the shared estimate logic considers unsynth."""

    sessions = _discover_raw_sessions(raw_dir)
    synth_state: dict[str, float]
    if state_file is None and raw_dir is not None:
        try:
            provided = Path(raw_dir).resolve()
            default = RAW_SESSIONS.resolve()
            if provided != default:
                synth_state = {}
            else:
                synth_state = _load_state(state_file)
        except OSError:
            synth_state = _load_state(state_file)
    else:
        synth_state = _load_state(state_file)
    report = synthesize_estimate_report(
        raw_sessions=sessions,
        state_keys=synth_state,
        wiki_sources_dir=wiki_sources_dir,
        raw_root=resolve_vault_dir(raw_dir, RAW_SESSIONS, "raw", "sessions"),
        docs_root=(raw_dir.parent / "docs") if raw_dir is not None else resolve_vault_dir(None, RAW_DOCS, "raw", "docs"),
        include_subagents=include_subagents,
        exclude_headless=exclude_headless,
        exclude_empty=exclude_empty,
    )
    out: set[str] = set()
    for it in report.get("unsynth_items", []):
        rel = str(it.get("rel", "")).strip()
        if rel:
            out.add(rel)
    return out


def refresh_synth_pending(
    *,
    raw_dir: Path | None = None,
    docs_dir: Path | None = None,
    wiki_sources_dir: Path | None = None,
    state_file: Path | None = None,
    include_subagents: str | None = None,
    exclude_headless: bool | None = None,
    exclude_empty: bool | None = None,
    backend: BaseSynthesizer | None = None,
) -> dict[str, Any]:
    """Compute unsynth backlog and persist it in unified state.

    ``backend`` (optional) sets the usable body budget the doc chunk estimate
    uses — the run's own backend, so the priced calls match the real ones (#311).
    When omitted, the configured LLM backend is resolved from sessions config
    (same rule as ``synth --estimate``), so ``build`` / ``add`` / migrate
    refresh cannot overwrite run-time doc pricing with the generic 7k budget.

    Stores a lightweight pending list under ``synth.pending`` so users can
    inspect backlog risk before running `llmwiki synthesize`/`llm-wiki-add`.
    The backlog honors ``filters.include_subagents`` (#30) so ``queue status``
    doesn't count skipped subagents as permanently-pending — resolved from the
    user's config when the caller doesn't pass a mode explicitly.
    """
    sources_out = resolve_vault_dir(wiki_sources_dir, WIKI_SOURCES, "wiki", "sources")
    config = _load_sessions_config()
    if include_subagents is None:
        include_subagents = resolve_include_subagents(config)
    if exclude_headless is None:
        exclude_headless = resolve_exclude_headless(config)
    if exclude_empty is None:
        exclude_empty = resolve_exclude_empty(config)
    if backend is None:
        resolved = resolve_backend(config)
        backend = resolved if resolved.is_llm else None
    raw_sessions = _discover_raw_sessions(raw_dir)
    state = _load_state(state_file)
    report = synthesize_estimate_report(
        raw_sessions=raw_sessions,
        state_keys=state,
        wiki_sources_dir=sources_out,
        raw_root=resolve_vault_dir(raw_dir, RAW_SESSIONS, "raw", "sessions"),
        docs_root=docs_dir or ((raw_dir.parent / "docs") if raw_dir is not None else resolve_vault_dir(None, RAW_DOCS, "raw", "docs")),
        include_subagents=include_subagents,
        exclude_headless=exclude_headless,
        exclude_empty=exclude_empty,
        backend=backend,
    )
    pending: list[dict[str, Any]] = []
    for it in report.get("unsynth_items", []):
        rel = str(it.get("rel", "")).strip()
        if not rel:
            continue
        pending.append(
            {
                "rel": rel,
                "source": str(it.get("source_file", "")),
                "project": str(it.get("project", "unknown")),
                "is_doc": bool(it.get("is_doc", False)),
                "mtime": str(it.get("mtime", "")),
                "agent": str(it.get("agent", "")),
                "usd": float(it.get("usd", 0.0) or 0.0),
            }
        )

    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    # wiki_sources_dir points at wiki/sources/; review stubs live under wiki/.
    wiki_dir = sources_out.parent
    pipeline = apply_review_summary_to_pipeline(
        {
            "stages": list(report.get("pipeline_stages") or ["raw", "synthesized"]),
            "rows": list(report.get("pipeline_rows") or []),
            "updated_at": stamp,
        },
        wiki_dir,
    )
    # Current-state wiki/sources file counts (#81) — reuse the estimate
    # report's scan_wiki_sources_disk pass (no second filesystem walk).
    pages_on_disk = int(report.get("source_pages_on_disk", 0) or 0)
    page_stubs = int(report.get("source_page_stubs", 0) or 0)
    page_sessions = int(report.get("source_pages_sessions", 0) or 0)
    page_docs = int(report.get("source_pages_docs", 0) or 0)
    page_other = int(report.get("source_pages_other", 0) or 0)

    merged_pipeline: dict[str, Any] = pipeline

    def _mut(s: dict[str, Any]) -> dict[str, Any]:
        nonlocal merged_pipeline
        synth = s.setdefault("synth", {})
        prev = synth.get("pipeline")
        topic_keys = (
            {k: v for k, v in prev.items() if k.startswith("topic_")}
            if isinstance(prev, dict)
            else {}
        )
        merged_pipeline = {**topic_keys, **pipeline}
        synth["pending"] = pending
        synth["pending_total"] = len(pending)
        synth["pending_updated_at"] = stamp
        synth["pipeline"] = merged_pipeline
        estimate = synth.get("estimate")
        if not isinstance(estimate, dict):
            estimate = {}
        estimate["source_pages_on_disk"] = pages_on_disk
        estimate["source_page_stubs"] = page_stubs
        estimate["source_pages_sessions"] = page_sessions
        estimate["source_pages_docs"] = page_docs
        estimate["source_pages_other"] = page_other
        synth["estimate"] = estimate
        return s

    _update_unified_state(_mut, _resolve_state_file(state_file))
    return {
        "pending_total": len(pending),
        "pending": pending,
        "pipeline": merged_pipeline,
        "updated_at": stamp,
        "source_pages_on_disk": pages_on_disk,
        "source_page_stubs": page_stubs,
        "source_pages_sessions": page_sessions,
        "source_pages_docs": page_docs,
        "source_pages_other": page_other,
    }


def _format_producer_breakdown(producers: dict[str, int]) -> str:
    """Render a synthesize run's per-producer counts as a short breakdown,
    e.g. ``2 Claude · 1 Cursor · 3 docs``. Agent buckets come first (most
    first), raw documents last. Empty string when nothing was produced —
    callers fall back to a bare count."""
    docs = producers.get("docs", 0)
    agents = [(k, v) for k, v in producers.items() if k != "docs" and v > 0]
    agents.sort(key=lambda kv: (-kv[1], kv[0]))
    parts = [f"{v} {k}" for k, v in agents]
    if docs > 0:
        parts.append(f"{docs} doc" if docs == 1 else f"{docs} docs")
    return " · ".join(parts)


def _append_log(
    title: str,
    *,
    log_path: Path | None = None,
    operation: str = "synthesize",
    details: dict[str, Any] | None = None,
) -> None:
    """Append a rich structured entry to wiki/log.md.

    Parameters
    ----------
    title : str
        Human-readable title for the log entry (e.g. "project/slug").
    log_path : Path, optional
        Override for the log file path — used by tests to avoid writing
        to the real wiki/log.md.  Defaults to ``WIKI_LOG``.
    operation : str
        Operation type: synthesize, ingest, query, lint, build, sync.
    details : dict, optional
        Rich details — created pages, updated pages, entities extracted, etc.
    """
    target = resolve_vault_dir(log_path, WIKI_LOG, "wiki", "log.md")
    if not target.parent.exists():
        return

    # Auto-archive when log exceeds 50 KB
    _auto_archive_log(target)

    date_str = datetime.now(UTC).strftime("%Y-%m-%d")
    lines = [f"\n## [{date_str}] {operation} | {title}\n"]
    if details:
        if details.get("processed"):
            lines.append(f"- Processed: {details['processed']}\n")
        if details.get("created"):
            lines.append(f"- Created: {', '.join(details['created'])}\n")
        if details.get("updated"):
            lines.append(f"- Updated: {', '.join(details['updated'])}\n")
        if details.get("entities"):
            lines.append(f"- Entities extracted: {', '.join(details['entities'])}\n")
        if details.get("errors"):
            lines.append(f"- Errors: {len(details['errors'])}\n")
        if details.get("deferred"):
            lines.append(f"- Deferred: {details['deferred']}\n")
    with open(target, "a", encoding="utf-8") as f:
        f.writelines(lines)


LOG_ARCHIVE_THRESHOLD = 50 * 1024  # 50 KB


def is_log_page(name: str) -> bool:
    """True for the wiki log or one of its yearly archives (a filename)."""
    return name == LOG_FILENAME or (
        name.startswith(LOG_ARCHIVE_PREFIX) and name.endswith(".md")
    )


def _auto_archive_log(log_path: Path) -> Path | None:
    """Archive log.md when it exceeds 50 KB. Returns archive path or None."""
    if not log_path.is_file():
        return None
    if log_path.stat().st_size < LOG_ARCHIVE_THRESHOLD:
        return None

    year = datetime.now(UTC).strftime("%Y")
    archive = log_path.parent / f"{LOG_ARCHIVE_PREFIX}{year}.md"

    content = log_path.read_text(encoding="utf-8")
    # Keep the header (first 5 lines), archive the rest
    lines = content.split("\n")
    header = "\n".join(lines[:5])
    body = "\n".join(lines[5:])

    # G-10 (#296): seed frontmatter on first write so lint's
    # frontmatter_completeness rule doesn't fail on the archive file.
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    first_write = not archive.is_file()
    if first_write:
        archive.write_text(
            f'---\ntitle: "Wiki log archive — {year}"\n'
            f'type: navigation\nauto_generated: true\n'
            f'last_updated: "{today}"\n---\n',
            encoding="utf-8",
        )

    # Append to archive
    with open(archive, "a", encoding="utf-8") as f:
        f.write(f"\n# Archived from log.md — {year}\n\n")
        f.write(body)

    # Reset log to header only
    log_path.write_text(header + "\n\n---\n", encoding="utf-8")
    return archive


def _rebuild_index(wiki_dir: Path) -> Path | None:
    """Reconcile ``wiki/index.md`` with the pages on disk (G-09 · #295, #71).

    Thin wrapper over :func:`llmwiki.reindex.reindex_wiki`, which owns the
    reconciliation for every caller — ``sync``, ``synthesize``, and
    ``remove``. The local implementation this replaced
    regenerated the ``## Sources`` / ``## Projects`` bullets from frontmatter
    on every run, which clobbered hand-written descriptions, ignored the
    ``(count)`` headings (so it appended a *second* count-less ``## Sources``
    below the seeded ``## Sources (0)``), and never touched entities,
    concepts, or syntheses.

    Returns the index path, or ``None`` for a wiki with no pages and no index.
    """
    plan = reindex_wiki(wiki_dir)
    return None if plan is None else plan.index_path


def _discover_raw_sessions(
    raw_dir: Path | None = None,
) -> list[tuple[Path, dict[str, Any], str]]:
    """Walk raw/sessions/ and return (path, meta, body) for each .md file."""
    root = resolve_vault_dir(raw_dir, RAW_SESSIONS, "raw", "sessions")
    if not root.is_dir():
        return []
    out: list[tuple[Path, dict[str, Any], str]] = []
    for p in sorted(root.rglob("*.md")):
        if p.name.startswith("_"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, body = parse_frontmatter(text)
        out.append((p, meta, body))
    return out


def _discover_raw_docs(
    docs_dir: Path | None = None,
) -> list[tuple[Path, dict[str, Any], str]]:
    """Walk raw/docs/ and return (path, meta, body) for each .md file.

    #1: documents added through the manual path (kbbuilder
    ``wikiAddDocument`` → ``raw/docs/<slug>.md``) used to have no synthesis
    consumer. This mirrors :func:`_discover_raw_sessions` so added docs get
    distilled into wiki source pages too. Frontmatter is optional — a bare
    markdown file parses to ``({}, text)``.
    """
    root = resolve_vault_dir(docs_dir, RAW_DOCS, "raw", "docs")
    if not root.is_dir():
        return []
    out: list[tuple[Path, dict[str, Any], str]] = []
    for p in sorted(root.rglob("*.md")):
        if p.name.startswith("_"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, body = parse_frontmatter(text)
        out.append((p, meta, body))
    return out


def _chunk_markdown(text: str, max_chars: int) -> list[str]:
    """Split a document body into in-memory synth chunks of at most ``max_chars``.

    One document → N backend calls (#311): the budget is the active backend's
    :meth:`~BaseSynthesizer.usable_body_chars`, so nothing is silently
    truncated. Delegates to the shared section chunker (heading boundaries,
    then paragraphs, then lines, then a hard slice) that ``add`` also uses;
    the estimate calls this same function, so the priced chunk count is the
    run's call count. A body that already fits is returned unchanged as
    ``[text]``. Splitting drops only whitespace between chunks, never text; a
    code fence a split cuts through is closed and re-opened per chunk.
    """
    if len(text) <= max_chars:
        return [text]
    return [c.body for c in chunk_markdown_by_sections(text, max_chars)]


# ─── #351: AI-suggested tags ──────────────────────────────────────────

# Emitted by the LLM as the first line of its response — we strip it
# from the body before writing, merge the tags into the frontmatter.
# Format: ``<!-- suggested-tags: a, b, c -->``
_SUGGESTED_TAGS_RE = re.compile(
    r"^\s*<!--\s*suggested-tags:\s*(?P<body>[^>]*?)\s*-->\s*\n?",
    re.IGNORECASE,
)

# Cap on AI-suggested tags per page (deterministic baseline is separate
# and never counted against this budget).  5 keeps the frontmatter list
# readable and prevents runaway tag-space growth on noisy sessions.
_AI_TAG_CAP = 5

# Tags the LLM sometimes proposes that duplicate the deterministic
# baseline or add no value — drop silently so we don't pollute the tag
# space with boilerplate the pipeline already emits.
_AI_TAG_STOPWORDS = frozenset({
    "session-transcript", "session", "claude-code", "codex-cli", "cursor",
    "copilot-chat", "gemini-cli", "opencode", "chatgpt", "obsidian",
    "claude", "gpt", "gemini", "llama", "opus",
    "summary", "discussion", "conversation", "transcript",
    # Empty-ish noise from malformed LLM responses.
    "", "-", "tag", "tags",
})


_CONNECTIONS_HEADING_RE = re.compile(r"^##[ \t]+Connections[ \t]*$", re.M)
_NEXT_HEADING_RE = re.compile(r"^##[ \t]+", re.M)


def _dedupe_connections(body: str) -> str:
    """Drop repeat ``[[links]]`` from the ``## Connections`` section.

    Models sometimes list the same scope twice — the smaller ones more
    often, e.g. ``[[MCP]]`` in two bullets of one page. The graph already
    de-duplicates (``graph.py`` collects links into a set, and topic edge
    weights count distinct sessions), so this is a rendering fix, not a
    correctness one: the duplicate bullets are visible on the page.

    Only the Connections section is touched — the same scope named in
    ``## Summary`` and again under Connections is normal prose, not a
    repeat. The first bullet wins, since it carries the description the
    model wrote first.

    Matching is case-sensitive, so ``[[MCP]]`` and ``[[Mcp]]`` both
    survive: they are distinct nodes to the graph, and collapsing spelling
    variants is the topic-consolidation pass's job, not this one.
    """
    heading = _CONNECTIONS_HEADING_RE.search(body)
    if not heading:
        return body
    start = heading.end()
    nxt = _NEXT_HEADING_RE.search(body, start)
    end = nxt.start() if nxt else len(body)

    seen: set[str] = set()
    kept: list[str] = []
    for line in body[start:end].splitlines(keepends=True):
        targets = WIKILINK_RE.findall(line)
        if not targets:
            kept.append(line)          # blank lines, prose, "(none)" markers
            continue
        key = targets[0].strip()
        if key in seen:
            continue
        seen.add(key)
        kept.append(line)
    return body[:start] + "".join(kept) + body[end:]


def _ensure_contradictions(body: str) -> str:
    """Give the page a ``## Contradictions`` section with an honest result (#452).

    A missing section is appended at the end, and an empty one is filled in
    place, with :data:`NOT_CHECKED_SENTENCE`. A section holding only copies
    of that sentence keeps exactly one. When the sentence sits next to other
    content (a stitched multi-chunk document where one chunk recorded a
    conflict), only the sentence lines are dropped. Any other body stays
    verbatim.
    """
    span = section_span(body)
    if span is None:
        lead = body.rstrip("\n") + "\n\n" if body.strip() else ""
        return f"{lead}## Contradictions\n\n{NOT_CHECKED_SENTENCE}\n"
    start, end = span
    lines = body[start:end].splitlines(keepends=True)
    filled = [line for line in lines if line.strip()]
    sentences = [line for line in filled if is_not_checked_sentence(line)]
    if len(sentences) == len(filled):
        if len(sentences) == 1:
            return body
        tail = "\n" if end < len(body) else ""
        return f"{body[:start]}\n\n{NOT_CHECKED_SENTENCE}\n{tail}{body[end:]}"
    if not sentences:
        return body
    kept: list[str] = []
    dropped = False
    for line in lines:
        if is_not_checked_sentence(line):
            dropped = True
        elif not (dropped and kept and not kept[-1].strip() and not line.strip()):
            kept.append(line)          # skip only the blank run a drop leaves
    return body[:start] + "".join(kept) + body[end:]


def _extract_suggested_tags(body: str) -> tuple[list[str], str]:
    """Pull the ``<!-- suggested-tags: … -->`` block off the top of
    ``body`` and return ``(tags, cleaned_body)``.

    Invariants:

    * Missing / malformed block → ``([], body)`` (body untouched).
    * Tags are kebab-cased + lowercased + deduped preserving order.
    * Empty strings / stop-words filtered out.
    * Hard-capped at :data:`_AI_TAG_CAP` before stop-word filtering so
      a noisy LLM can't drown out the cap check.

    Runs in pure Python — no LLM call.  This just parses whatever the
    synthesizer already produced.
    """
    m = _SUGGESTED_TAGS_RE.match(body)
    if not m:
        return [], body
    raw = m.group("body") or ""
    cleaned_body = body[m.end():]
    # Split on comma, normalise each.
    tags: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        t = part.strip().lower().replace(" ", "-")
        if not t or t in seen or t in _AI_TAG_STOPWORDS:
            continue
        tags.append(t)
        seen.add(t)
        if len(tags) >= _AI_TAG_CAP:
            break
    return tags, cleaned_body


def _merge_tags(
    baseline: list[str],
    suggested: list[str],
    existing: list[str] | None = None,
) -> list[str]:
    """Merge the three tag sources into the final frontmatter list.

    Precedence (first-win, order preserved):

    1. Maintainer-curated ``existing`` tags (preserve on re-synthesize).
    2. Deterministic ``baseline`` (adapter + project + model family).
    3. AI-``suggested`` topical tags — only if they don't collide with
       or near-duplicate something already in 1 or 2.

    Near-duplicate detection uses ``tags.near_duplicate_tags`` so we
    reject ``prompt-cache`` when ``prompt-caching`` is already present.
    """
    # Local import to avoid a circular at module load.

    out: list[str] = []
    seen: set[str] = set()

    def _push(tag: str) -> None:
        t = tag.strip()
        if not t:
            return
        key = t.lower()
        if key in seen:
            return
        out.append(t)
        seen.add(key)

    for t in (existing or []):
        _push(t)
    for t in baseline:
        _push(t)
    # For each suggested tag, skip if a near-duplicate already exists.
    # Uses a tighter threshold (0.80) than the CLI default (0.85) — we
    # want auto-merge to be conservative so ``prompt-cache`` (0.846 vs
    # ``prompt-caching``) gets rejected at ingest time.  Maintainers can
    # still add it explicitly via ``llmwiki tag add``.
    if suggested:
        existing_snapshot = list(out)
        for candidate in suggested:
            candidate_lc = candidate.lower()
            # Cheap prefix check: one is a prefix of the other.
            def _substr_near(a: str, b: str) -> bool:
                a_l, b_l = a.lower(), b.lower()
                if a_l == b_l:
                    return True
                shorter, longer = sorted((a_l, b_l), key=len)
                return len(shorter) >= 5 and shorter in longer
            if any(_substr_near(candidate, existing_t) for existing_t in existing_snapshot):
                continue
            # Expensive fuzzy check for other near-dupes (typos, plural, etc.).
            entries = [
                TagEntry(page=Path("/virtual"), field="tags", tag=t)
                for t in existing_snapshot + [candidate]
            ]
            dups = near_duplicate_tags(entries, threshold=0.80)
            collides = any(
                candidate_lc in (a.lower(), b.lower()) and a.lower() != b.lower()
                for (a, b, _score) in dups
            )
            if collides:
                continue
            _push(candidate)
            existing_snapshot.append(candidate)
    return out


def _derive_baseline_tags(meta: dict[str, Any], *, is_doc: bool = False) -> list[str]:
    """Return a never-empty baseline tag list for synthesized source pages.

    Takes the raw session's ``meta["tags"]`` and augments it with tags
    derived from the project slug + model (when the raw list is empty
    or just carries the boilerplate ``[session-transcript]``).  The
    goal: **every** synthesized page leaves the pipeline with at least
    one meaningful tag so filters / graph chips / the new
    ``tags_topics_convention`` lint rule don't see empty lists.

    ``is_doc`` marks a document source (``raw/docs/``). A document is not a
    transcript, so it never gets the ``session-transcript`` stamp (#307) — it
    already arrives tagged ``wiki-add``/``raw-doc`` from the writer, and the
    false stamp made every added doc read as a session in tag filters.
    """
    out: list[str] = []
    seen: set[str] = set()
    # Start with whatever the raw frontmatter shipped.
    for t in meta.get("tags", []) or []:
        t = str(t).strip()
        if t and t not in seen:
            out.append(t)
            seen.add(t)
    # Ensure the source stamp routing reads is there. For a session that is
    # the adapter stamp (claude-code / codex-cli / obsidian / …), at least as
    # session-transcript; for a document it is the raw-doc stamp the writer
    # normally ships, which also keeps this list non-empty for a hand-placed
    # doc that has no frontmatter at all.
    if is_doc:
        if "raw-doc" not in seen and "wiki-add" not in seen:
            out.append("raw-doc")
            seen.add("raw-doc")
    elif "session-transcript" not in seen and "claude-code" not in seen:
        out.append("session-transcript")
        seen.add("session-transcript")
    # Add the project slug as a tag so filters-by-project work out-of-the-box.
    project = str(meta.get("project", "") or "").strip()
    if project and project != "unknown" and project not in seen:
        out.append(project)
        seen.add(project)
    # Model family as a coarse bucket (claude-sonnet-4-6 → claude).
    model = str(meta.get("model", "") or "").strip().lower()
    for family in ("claude", "gpt", "gemini", "llama", "opus"):
        if family in model and family not in seen:
            out.append(family)
            seen.add(family)
            break
    return out


def _build_source_page(
    meta: dict[str, Any],
    synthesized_body: str,
    existing_page_path: Path | None = None,
    *,
    is_doc: bool = False,
    suggested_tags: list[str] | None = None,
) -> str:
    """Combine frontmatter + synthesized body into a full wiki source page.

    ``suggested_tags`` carries the union of a stitched multi-chunk document's
    per-chunk suggestions (#311); the stitched body no longer holds a
    suggested-tags comment, and the per-comment cap does not apply to the union.

    #351: If the ``synthesized_body`` starts with a
    ``<!-- suggested-tags: ... -->`` block (emitted by the LLM per the
    ``source_page.md`` prompt), the tags are extracted, de-duplicated
    against the deterministic baseline, and merged into the frontmatter.
    The comment is stripped from the body so it never reaches the
    rendered site.

    If ``existing_page_path`` points at an existing wiki source file,
    its current frontmatter ``tags`` are preserved verbatim (maintainer
    curation is never overwritten on re-synthesize).

    ``is_doc`` comes from the discovery that produced this source and only
    steers the baseline tags — see :func:`_derive_baseline_tags`.
    """
    slug = meta.get("slug", "unknown")
    title = meta.get("title", f"Source: {slug}")
    project = meta.get("project", "unknown")
    date = meta.get("date", "")
    model = meta.get("model", "")
    source_file = meta.get("source_file", "")

    # #351: pull AI-suggested tags off the top of the body.
    ai_tags, clean_body = _extract_suggested_tags(synthesized_body)
    if suggested_tags is not None:
        ai_tags = list(suggested_tags)
    clean_body = _dedupe_connections(clean_body)
    clean_body = _ensure_contradictions(clean_body)

    # Preserve any maintainer-curated tags on re-synthesize.
    # #py-h5 (#584): the broad `except Exception` was eating real
    # parse failures + unicode errors silently, dropping the curated
    # tags on every regression. Narrow to the failures that are
    # actually expected here (file read OSError, frontmatter format
    # issues): everything else (MemoryError, KeyboardInterrupt,
    # surprise type errors) bubbles up so the regression is visible
    # instead of silently producing a tag-loss diff.
    existing_tags: list[str] = []
    if existing_page_path is not None and existing_page_path.exists():
        try:
            existing_meta, _existing_body = parse_frontmatter(
                existing_page_path.read_text(encoding="utf-8")
            )
            # Frontmatter types a bare `10.3` tag as a float, and a
            # hand-edited `tags: 10.3` as a scalar rather than a list (#370).
            raw_tags = existing_meta.get("tags") or []
            if not isinstance(raw_tags, list):
                raw_tags = [raw_tags]
            existing_tags = [str(t) for t in raw_tags]
        except (OSError, ValueError, UnicodeDecodeError) as e:
            # Log loud — silent drop is what #584 was about.
            print(
                f"warning: could not preserve tags from "
                f"{existing_page_path}: {e}",
                file=sys.stderr,
            )
            existing_tags = []

    baseline = _derive_baseline_tags(meta, is_doc=is_doc)
    tags = _merge_tags(baseline, ai_tags, existing_tags)

    fm = [
        "---",
        f'title: "{title}"',
        "type: source",
        f"tags: {format_inline_list(tags)}",
        f"date: {date}",
        f"source_file: {source_file}",
        f"project: {project}",
        f"model: {model}",
        f"last_updated: {datetime.now(UTC).strftime('%Y-%m-%d')}",
        "---",
        "",
    ]
    return "\n".join(fm) + clean_body


def _synthesize_one(
    item: dict[str, Any],
    *,
    backend: BaseSynthesizer,
    prompt_template: str,
    sources_out: Path,
    chunk_max: int,
    write_lock: threading.Lock,
    stop_event: threading.Event,
) -> dict[str, Any]:
    """Synthesize one raw source into its one wiki page and report what happened.

    Runs on a worker thread (#118), so it touches nothing the run shares:
    state, summary counters, producer tallies and stdout all belong to the
    caller, which applies them from the record returned here::

        {rel, mtime, project, is_doc, meta, slug,
         written, protected, protected_pages, error,
         deferred, usage_limit, usage_reset, chunks, failed_chunk}

    A document longer than ``chunk_max`` (the backend's usable body budget,
    #311) is chunked in memory and each chunk goes to the backend; the outputs
    are stitched into ONE page, written only after every chunk succeeded. A
    chunk that fails — error, usage limit, a stop signal — fails the whole
    document: nothing is written, so no complete-looking prefix page appears and
    a curated page is never replaced by a partial. ``chunks`` is the chunk
    count; ``failed_chunk`` is the 1-based chunk that failed (diagnostics only —
    success and failure are per document).

    ``stop_event`` is the run's clean-stop signal (#181). A worker that finds
    it set returns ``deferred`` without calling the backend; a worker whose
    backend raises :class:`BackendUsageLimitError` sets it, so no later
    source reaches the exhausted backend.

    ``written`` and ``protected_pages`` name the pages this source wrote and
    the ones a real page kept it from overwriting. Any failure lands in
    ``error`` rather than propagating, so one bad source cannot end the run —
    including a failure to derive the slug, the page filename or the chunks,
    which is why that derivation happens inside the guard rather than before it.

    ``write_lock`` serializes the read-existing → decide → write sequence on
    each page, and only that: two sources in one batch can derive the same
    target filename, and the tag-preserving read plus the stub guard's read
    must not interleave with another thread's write of the same file. The
    backend call is deliberately outside it — that is the work being overlapped.
    """
    p, meta, body = item["path"], item["meta"], item["body"]
    project = item["project"]
    result: dict[str, Any] = {
        "rel": item["rel"],
        "mtime": None,
        "project": project,
        "is_doc": bool(item["is_doc"]),
        "meta": meta,
        "slug": p.stem,
        "written": [],
        "protected": 0,
        "protected_pages": [],
        "error": None,
        # #181: a deferred source was not synthesized and stays pending —
        # either the backend's quota ran out on it (`usage_limit`) or the run
        # was already stopping when a worker picked it up.
        "deferred": False,
        "usage_limit": False,
        "usage_reset": None,
        "chunks": 1,
        "failed_chunk": None,
    }
    if stop_event.is_set():
        result["deferred"] = True
        return result

    try:
        # G-21 (#307): slug is normalised (spaces → hyphens, filesystem-unsafe
        # chars stripped) and G-06 (#292): date-prefixed so Claude Code's
        # 3-word auto-slugs can't silently collide. Output path is
        # `wiki/sources/<project>/<YYYY-MM-DD>-<slug>.md`.
        result["slug"] = _normalise_slug(str(meta.get("slug", p.stem)))
        filename = synth_page_filename(meta, p.stem)
        # #311: one stored document is at most MAX_DOC_MARKDOWN_BYTES; a legacy
        # raw doc over it is refused here (no backend call, no page, no state).
        if item["is_doc"]:
            too_big = doc_size_error(body, str(item["rel"]))
            if too_big:
                raise ValueError(too_big)
        # #311: a doc longer than the backend's usable body budget is chunked
        # in memory (one backend call per chunk) and stitched into one page.
        # Sessions are never chunked.
        chunks = _chunk_markdown(body, chunk_max) if item["is_doc"] else [body]
        total_chunks = len(chunks)
        result["chunks"] = total_chunks
        out_dir = sources_out / project
        out_dir.mkdir(parents=True, exist_ok=True)
        chunk_bodies: list[str] = []
        chunk_tags: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            if idx > 1 and stop_event.is_set():
                # The run is stopping: a partial document is never written.
                result["deferred"] = True
                result["failed_chunk"] = idx
                return result
            try:
                # #py-h7 (#585): pass the raw template — backends own
                # rendering. The pipeline hands over the unrendered
                # template; each backend renders it with the format it was
                # designed against (textual vs JSON meta).
                # A document chunk (≤ the usable budget) goes through the
                # document entry point so it is sent whole; a session keeps
                # the historical body cap (#311).
                send = (
                    backend.synthesize_document_chunk
                    if item["is_doc"]
                    else backend.synthesize_source_page
                )
                # #308: tell the model a chunk is one part of a larger
                # document, so it does not summarise a fragment as the whole.
                send_meta = (
                    {**meta, "chunk": f"{idx} of {total_chunks}"}
                    if total_chunks > 1
                    else meta
                )
                synthesized = send(chunk, send_meta, prompt_template)
            except (BackendUsageLimitError, BackendConfigurationError):
                result["failed_chunk"] = idx
                raise
            except Exception as e:
                result["failed_chunk"] = idx
                if total_chunks > 1:
                    raise RuntimeError(f"chunk {idx}/{total_chunks}: {e}") from e
                raise
            if total_chunks == 1:
                chunk_bodies.append(synthesized)
                continue
            tags, clean = _extract_suggested_tags(synthesized)
            chunk_bodies.append(clean)
            for tag in tags:
                if tag not in chunk_tags:
                    chunk_tags.append(tag)

        # Every chunk succeeded — only now is there a page to write.
        if total_chunks == 1:
            stitched, suggested = chunk_bodies[0], None
        else:
            stitched, suggested = stitch_chunk_bodies(chunk_bodies), chunk_tags
        out_path = out_dir / f"{filename}.md"
        with write_lock:
            # #351: pass the existing path so maintainer-curated tags
            # are preserved on re-synthesize.
            page_content = _build_source_page(
                meta,
                stitched,
                existing_page_path=out_path,
                is_doc=bool(item["is_doc"]),
                suggested_tags=suggested,
            )
            # Stub output (dummy backend, agent-delegate pending
            # sentinel) must never replace a real synthesized page —
            # not even under --force. A stub carries no link data,
            # so the swap silently destroys the knowledge graph.
            protected = False
            if _is_stub_page(page_content) and out_path.exists():
                try:
                    existing = out_path.read_text(encoding="utf-8")
                except OSError:
                    existing = ""
                if existing and not _is_stub_page(existing):
                    result["protected"] += 1
                    result["protected_pages"].append(filename)
                    protected = True
            if not protected:
                out_path.write_text(page_content, encoding="utf-8")
        if not protected:
            result["written"].append(filename)

        # Read once per source, after all chunks succeed: the caller stores it
        # as this source's state entry.
        result["mtime"] = p.stat().st_mtime
    except BackendConfigurationError as e:
        stop_event.set()
        result["configuration_error"] = True
        result["error"] = str(e)
    except BackendUsageLimitError as e:
        # Not this source's fault: it stays pending with no state entry, and
        # no worker that has not reached the backend yet calls it.
        stop_event.set()
        result["deferred"] = True
        result["usage_limit"] = True
        result["usage_reset"] = e.reset
    except Exception as e:
        result["error"] = str(e)
    return result


#: Exit code of a synth run stopped by Ctrl+C (#145).
SYNTH_INTERRUPT_EXIT = 130
#: Exit code of a synth run stopped by an exhausted backend quota (#181);
#: EX_TEMPFAIL, so a scheduler can retry after the reset.
SYNTH_USAGE_LIMIT_EXIT = 75


def synth_stop_exit_code(summary: Mapping[str, Any]) -> int:
    """Return the exit code a clean stop maps to, or 0 when the run was not stopped.

    ``summary`` is what :func:`synthesize_new_sessions` returned: an
    ``interrupted`` run exits 130, a ``usage_limit`` run exits 75.
    """
    if summary.get("interrupted"):
        return SYNTH_INTERRUPT_EXIT
    if summary.get("usage_limit") is not None:
        return SYNTH_USAGE_LIMIT_EXIT
    return 0


def _landed_on_disk(res: Mapping[str, Any], sources_out: Path) -> bool:
    """True when a source's result wrote pages that are all on disk.

    Requires ``error is None``, a non-empty ``written`` list, a recorded
    ``mtime``, and each named file under ``sources_out/<project>/``. A source
    whose only outcome was a protected stub (nothing new on disk) does not
    qualify, so a resume re-attempts it.
    """
    written = res.get("written") or []
    if res.get("error") is not None or not written or res.get("mtime") is None:
        return False
    out_dir = sources_out / str(res["project"])
    return all((out_dir / f"{name}.md").is_file() for name in written)


def _kill_in_flight(backend: BaseSynthesizer) -> None:
    """Ask the backend to stop its in-flight provider calls; never raises (#181)."""
    kill = getattr(backend, "kill_in_flight", None)
    if not callable(kill):
        return
    try:
        killed = kill()
    except Exception:
        return
    if isinstance(killed, int) and killed > 0:
        print(
            f"Stopped {killed} in-flight synthesizer process(es); "
            "their pages stay pending.",
            file=sys.stderr,
        )


def _print_stop_line(
    reason: str, *, completed: int, total: int, in_flight: int, reset: str | None
) -> None:
    """Print the single line announcing a clean stop (#181)."""
    if reason == "interrupt":
        print(
            f"\nInterrupted after {completed}/{total} source(s) — "
            f"waiting for {in_flight} page(s) already in flight."
        )
        return
    if reason == "configuration":
        print(f"Check the backend configuration before resuming. Waiting for {in_flight} page(s).")
        return
    resets = f" (resets {reset})" if reset else ""
    print(
        f"\nStopped after {completed}/{total} source(s) — backend "
        f"usage limit{resets}; waiting for {in_flight} page(s) "
        "already in flight."
    )


def _record_abandoned_pages(
    futures: list[Future[dict[str, Any]]],
    state: dict[str, Any],
    state_file: Path | None,
    sources_out: Path,
) -> bool:
    """Persist the sources whose pages landed but were never drained (#118/#147).

    Called when the drain is abandoned. A worker that already wrote its page
    is invisible to the run's bookkeeping — it has no state entry, so the next
    run pays the backend for that page a second time. Cancelled futures never
    ran and are ignored; every other future is awaited (the executor's
    shutdown joins those threads anyway).

    A source is recorded only when :func:`_landed_on_disk` holds for it, so a
    page killed or failed mid-call is never marked done.

    Returns True when at least one written page was found on disk (whether or
    not the state file save succeeds).

    Never raises: it runs while another exception is propagating, and masking
    that exception would hide why the run stopped.
    """
    recorded = False
    any_written = False
    for future in futures:
        if future.cancelled():
            continue
        try:
            res = future.result()
        except (Exception, CancelledError):
            continue
        if not _landed_on_disk(res, sources_out):
            continue
        any_written = True
        state[str(res["rel"])] = res["mtime"]
        recorded = True
    if recorded:
        try:
            _save_state(state, state_file)
        except Exception:
            pass
    return any_written


def synthesize_new_sessions(
    backend: BaseSynthesizer | None = None,
    raw_dir: Path | None = None,
    wiki_sources_dir: Path | None = None,
    dry_run: bool = False,
    force: bool = False,
    log_path: Path | None = None,
    state_file: Path | None = None,
    docs_dir: Path | None = None,
    doc_chunk_max_chars: int | None = None,
    include_sessions: bool = True,
    include_docs: bool = True,
    only_paths: set[Path] | set[str] | None = None,
    include_subagents: str | None = None,
    exclude_headless: bool | None = None,
    exclude_empty: bool | None = None,
    concurrency: int | None = None,
) -> dict[str, Any]:
    """Main entry point. Returns a summary dict:

    {
        "total_scanned": int,
        "new_files": int,
        "synthesized": int,
        "skipped": int,
        "errors": list[str],
        "deferred": int,
        "backend": str,
    }

    A clean stop (#181) adds ``interrupted: True`` for Ctrl+C or
    ``usage_limit: {"reset": str | None}`` for an exhausted backend quota.
    Pages already in flight are drained as usual; ``deferred`` counts the
    sources that were not synthesized and stay pending for the next run.

    ``include_sessions`` / ``include_docs`` — restrict the scan to one
    corpus (CLI ``--sessions-only`` / ``--docs-only``). Both default True.

    ``only_paths`` — when set, only synthesize these raw files (resolved
    paths). Used by ``llmwiki add`` so a single add does not drain the
    whole unsynthesized backlog.

    ``concurrency`` — how many source pages to synthesize at once; falls
    back to ``synthesis.concurrency`` in config when None.
    """
    if backend is None:
        backend = DummySynthesizer()

    if not backend.is_available():
        return {
            "total_scanned": 0,
            "new_files": 0,
            "synthesized": 0,
            "skipped": 0,
            "errors": [f"Backend {backend.name} is not available"],
            "backend": backend.name,
        }

    reset_usage = getattr(backend, "reset_usage", None)
    if callable(reset_usage):
        reset_usage()

    sources_out = resolve_vault_dir(wiki_sources_dir, WIKI_SOURCES, "wiki", "sources")
    # #30: resolve the subagent policy once. In "only-raw" (the default),
    # subagent transcripts are skipped here even under --force — the flag means
    # "redo synthesis", not "override which sessions are eligible".
    if include_subagents is None:
        include_subagents = resolve_include_subagents(_load_sessions_config())
    else:
        include_subagents = resolve_include_subagents(
            {"filters": {"include_subagents": include_subagents}}
        )
    # #8 follow-up: same policy the estimate applies, resolved the same way,
    # so `--estimate` and a real run never disagree about what is eligible.
    if exclude_headless is None:
        exclude_headless = resolve_exclude_headless(_load_sessions_config())
    else:
        exclude_headless = bool(exclude_headless)
    if exclude_empty is None:
        exclude_empty = resolve_exclude_empty(_load_sessions_config())
    else:
        exclude_empty = bool(exclude_empty)
    # #118: an explicit value goes through the same helper as the saved one,
    # so a library caller cannot inject an out-of-range worker count.
    if concurrency is None:
        concurrency = resolve_synth_concurrency(_load_sessions_config())
    else:
        concurrency = resolve_synth_concurrency({"synthesis": {"concurrency": concurrency}})
    prompt_template = _load_prompt_template("session")
    document_template = _load_prompt_template("document")
    state_file = _resolve_state_file(state_file)
    state = {} if force else _load_state(state_file)
    # #311: chunk to the ACTIVE backend's usable body budget so no chunk is
    # silently truncated by the backend. ``doc_chunk_max_chars`` can only
    # tighten it (tests / small-context overrides), never exceed it.
    chunk_max = max(1, int(backend.usable_body_chars()))
    if doc_chunk_max_chars:
        chunk_max = min(chunk_max, int(doc_chunk_max_chars))
    only_resolved: set[Path] | None = None
    if only_paths is not None:
        only_resolved = {Path(p).expanduser().resolve() for p in only_paths}

    # #1: synthesize BOTH session transcripts and manually-added docs.
    # Sessions keep their existing rel state-keys (relative to the sessions
    # root) so pre-existing .llmwiki-synth-state.json files stay valid.
    # Docs are namespaced with a ``docs::`` rel prefix and grouped under a
    # ``docs`` pseudo-project. The docs root defaults to the sibling
    # ``raw/docs`` of whatever sessions root was given.
    session_base = resolve_vault_dir(raw_dir, RAW_SESSIONS, "raw", "sessions")
    docs_base = docs_dir or (raw_dir.parent / "docs" if raw_dir else resolve_vault_dir(None, RAW_DOCS, "raw", "docs"))
    # When only_paths is set (llmwiki add), skip the full unsynth scan —
    # we only care about the explicit allow-list below.
    unsynth_session_rels: set[str] = set()
    if include_sessions and only_resolved is None:
        unsynth_session_rels = discover_unsynth_session_rels(
            raw_dir=raw_dir,
            wiki_sources_dir=wiki_sources_dir,
            state_file=state_file,
            include_subagents=include_subagents,
            exclude_headless=exclude_headless,
            exclude_empty=exclude_empty,
        )

    items: list[dict[str, Any]] = []
    if include_sessions:
        for p, meta, body in _discover_raw_sessions(raw_dir):
            # #30: "only-raw" keeps subagents in raw/ but out of synthesis — even
            # when --force or an explicit only_paths list would otherwise pull them
            # in. Switching to "all" is the only way to make them eligible.
            if include_subagents == "only-raw" and is_subagent(
                meta if isinstance(meta, dict) else {}, p
            ):
                continue
            # Headless runs are the wiki's own agent-CLI calls; synthesizing them
            # summarizes our own output and breeds more of them. Skipped even
            # under --force/only_paths, exactly like the subagent rule above.
            if exclude_headless and is_headless(meta if isinstance(meta, dict) else {}):
                continue
            if exclude_empty and is_empty_session(meta if isinstance(meta, dict) else {}):
                continue
            if only_resolved is not None:
                try:
                    if p.resolve() not in only_resolved:
                        continue
                except OSError:
                    continue
            else:
                rel = str(p.relative_to(session_base))
                if rel not in unsynth_session_rels and not force:
                    continue
            rel = str(p.relative_to(session_base))
            items.append({
                "path": p, "meta": meta, "body": body,
                "rel": rel,
                "project": meta.get("project", p.parent.name),
                "is_doc": False,
            })
    if include_docs:
        for p, meta, body in _discover_raw_docs(docs_base):
            if only_resolved is not None:
                try:
                    if p.resolve() not in only_resolved:
                        continue
                except OSError:
                    continue
            # Group under the doc's own project if it declares one, else the
            # ``docs`` pseudo-project. Inject it into meta too so the built
            # page's `project:` frontmatter matches where the page lives —
            # otherwise the index/graph mis-group it as ``unknown``.
            doc_project = meta.get("project") or "docs"
            rel = DOCS_REL_PREFIX + str(p.relative_to(docs_base))
            # #307: raw docs carry `source:` (where the doc came from), never
            # `source_file:` — nothing in raw/ states which file the doc IS.
            # Derive it here so the synthesized page can claim its provenance;
            # a re-synth heals a page written before this, and raw/ is never
            # touched. A doc that does declare one keeps it.
            doc_meta = {**meta, "project": doc_project}
            if not str(doc_meta.get("source_file", "") or "").strip():
                doc_meta["source_file"] = raw_source_key(rel, is_doc=True)
            items.append({
                "path": p, "meta": doc_meta, "body": body,
                "rel": rel,
                "project": doc_project,
                "is_doc": True,
            })

    # Split the source-page scan once: real keys drive the dedup guard
    # below, stub keys keep filler slots in the backlog (#24).
    real_source_keys, stub_source_keys = _scan_source_page_keys(sources_out)

    new_items: list[dict[str, Any]] = []
    dedup_skipped = 0
    for it in items:
        try:
            mtime = it["path"].stat().st_mtime
        except OSError:
            continue
        # A state entry only means "done" when the page it produced is a real
        # one. A stub still on disk is pending work, so re-synthesize it (#24).
        # It is found either by the source key it claims — which holds for a
        # page an older release filed under another name — or at the pages this
        # source actually wrote. One document is one page (#311); a legacy
        # vault's ``--part-NN`` pages still count until a real canonical page
        # supersedes them, and a real part does not cover a stub one. The
        # write-guard below keeps a real page safe from a stub.
        rel = str(it["rel"])
        source_key = raw_source_key(rel, is_doc=bool(it["is_doc"]))
        targets = source_pages_for_backlog(
            sources_out / str(it["project"]),
            synth_page_filename(it["meta"], it["path"].stem),
            is_doc=bool(it["is_doc"]),
        )
        # #147: a real page whose Connections lack parseable (entity|concept)
        # kinds is still pending — rewrite in place at the derived target.
        derived_needs_topics_rewrite = any(
            page_needs_topics_rewrite(t) for t in targets
        )
        page_is_pending = (
            source_key in stub_source_keys
            or any(page_is_stub(t) for t in targets)
            or derived_needs_topics_rewrite
        )
        if source_synth_is_done(
            rel, state, mtime, force=force, page_is_pending=page_is_pending
        ):
            continue
        # Dedup guard (#37): a REAL page under any folder/slug already claims
        # this source. A hand-written page lives outside synth state and off
        # the derived target path, so neither the state check above nor the
        # write-guard below sees it — synth would drop a sibling duplicate.
        # Skip only when the real page is elsewhere: a real page AT the derived
        # target is the normal overwrite/protect path, and --force re-synthesizes.
        # #147: when the derived target itself needs a topics rewrite, do not
        # take this continue — rewrite in place. Dedup-elsewhere still skips
        # (do not invent a second page for a claim filed under another name).
        derived_has_real = any(
            t.exists() and not page_is_stub(t) for t in targets
        )
        if (
            not force
            and source_key in real_source_keys
            and not derived_has_real
            and not derived_needs_topics_rewrite
        ):
            dedup_skipped += 1
            continue
        new_items.append(it)
    if dedup_skipped:
        # One line for the lot (#265): these are pages filed under a name the
        # writer no longer derives, and the offline migration re-files them.
        vault_root = Path(sources_out).resolve().parent.parent
        print(
            f"  skipped {dedup_skipped} source(s) already claimed by a real page "
            "under another name; run "
            f"`llmwiki migrate source-page-paths --vault {vault_root}` to move them"
        )

    summary: dict[str, Any] = {
        "total_scanned": len(items),
        "new_files": len(new_items),
        "synthesized": 0,
        "skipped": dedup_skipped,
        "protected": 0,
        "errors": [],
        "deferred": 0,
        "backend": backend.name,
    }

    if dry_run:
        summary["skipped"] = len(new_items)
        print(
            f"[dry-run] Would synthesize {len(new_items)} new sources "
            f"using {backend.name}"
        )
        for it in new_items:
            print(f"  {it['meta'].get('slug', it['path'].stem)}")
        return summary

    # #54 / #147: vocabulary is filled once after the queue is known so job 1
    # (prepare_known_names) can refresh the cache first. Every job-2 page then
    # shares one byte-identical `{vocabulary}` prefix. Dummy / empty queue skip
    # the LLM call and still inject heuristic/cache vocabulary.
    wiki_dir = sources_out.parent
    total = len(new_items)
    # #181: a clean stop — Ctrl+C or an exhausted backend quota — cancels the
    # queue once and keeps draining the pages already in flight through the
    # normal handling below, then falls through to the regular tail.
    stop_reason: str | None = None
    if new_items and getattr(backend, "is_llm", False):
        try:
            prepare_known_names(wiki_dir, backend)
        except BackendConfigurationError as e:
            stop_reason = "configuration"
            summary["errors"].append(str(e))
            summary["deferred"] = total
        except BackendUsageLimitError as e:
            # The quota is already gone: no page would get through, so the
            # whole queue is deferred before a single page call.
            stop_reason = "usage_limit"
            summary["usage_limit"] = {"reset": e.reset}
            _print_stop_line(
                stop_reason, completed=0, total=total, in_flight=0, reset=e.reset
            )
            summary["deferred"] = total
            print(f"{total} source(s) deferred to the next run.")
    if stop_reason is None:
        prompt_template = _inject_vocabulary(prompt_template, wiki_dir)
        document_template = _inject_vocabulary(document_template, wiki_dir)
        print_synth_run_start(
            total=total, backend_name=backend.name, concurrency=concurrency
        )

    # #27: tally what each successful synthesis produced (raw doc vs which
    # agent's session) so the log entry carries a producer breakdown the
    # Analytics "Recent activity" widget renders verbatim.
    producers: dict[str, int] = {}

    # #118: pages are synthesized `concurrency` at a time, but every shared
    # mutation — state, summary, producers, stdout — happens here in the
    # draining thread, so none of them needs a lock. `write_lock` guards only
    # the per-page read-modify-write inside the workers.
    if new_items and stop_reason is None:
        write_lock = threading.Lock()
        stop_event = threading.Event()
        completed = 0
        source_errors = 0
        # Bookkeeping is idempotent per source, so a Ctrl+C that lands while a
        # result is being applied re-applies it on the next wait instead of
        # leaving its page on disk with no state entry: `handled` holds futures
        # fully applied, `counted` those already in the progress counters, and
        # `recorded` the sources whose state entry is written.
        handled: set[Future[dict[str, Any]]] = set()
        counted: set[Future[dict[str, Any]]] = set()
        recorded: set[str] = set()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:

            def _stop(reason: str, reset: str | None = None) -> None:
                nonlocal stop_reason
                stop_reason = reason
                stop_event.set()
                pool.shutdown(wait=False, cancel_futures=True)
                if reason == "interrupt":
                    summary["interrupted"] = True
                elif reason == "usage_limit":
                    summary["usage_limit"] = {"reset": reset}
                in_flight = sum(
                    1 for f in futures if not f.cancelled() and f not in handled
                )
                _print_stop_line(
                    reason, completed=completed, total=total,
                    in_flight=in_flight, reset=reset,
                )

            futures = [
                pool.submit(
                    _synthesize_one,
                    it,
                    backend=backend,
                    prompt_template=(
                        document_template if it["is_doc"] else prompt_template
                    ),
                    sources_out=sources_out,
                    chunk_max=chunk_max,
                    write_lock=write_lock,
                    stop_event=stop_event,
                )
                for it in new_items
            ]

            def _record_source(res: dict[str, Any]) -> None:
                # State is updated once per source, after all its parts
                # succeeded, so an interrupted run resumes at the remainder.
                rel = str(res["rel"])
                if rel in recorded:
                    return
                state[rel] = res["mtime"]
                _save_state(state, state_file)
                key = "docs" if res["is_doc"] else detect_agent_label(res["meta"])[0]
                summary["synthesized"] += 1
                producers[key] = producers.get(key, 0) + 1
                recorded.add(rel)
                try:
                    target_state = _resolve_state_file(state_file)
                    def _drop_pending(s: dict[str, Any], rel=rel) -> dict[str, Any]:
                        synth = s.setdefault("synth", {})
                        rows = synth.setdefault("pending", [])
                        if isinstance(rows, list):
                            rows = [r for r in rows if not (isinstance(r, dict) and str(r.get("rel", "")) == rel)]
                            synth["pending"] = rows
                            synth["pending_total"] = len(rows)
                        return s
                    _update_unified_state(_drop_pending, target_state)
                except Exception:
                    pass

            def _apply_result(future: Future[dict[str, Any]]) -> bool:
                """Apply one finished source; True when the wait must restart."""
                nonlocal completed, source_errors
                res = future.result()
                if res["deferred"]:
                    # Deferred, not failed: no state entry, still pending.
                    handled.add(future)
                    if res["usage_limit"] and stop_reason is None:
                        _stop("usage_limit", res["usage_reset"])
                        # Cancelled futures never complete, so restart the
                        # wait over the ones still in flight.
                        return True
                    return False
                if future not in counted:
                    completed += 1
                    summary["protected"] += res["protected"]
                    if res["error"] is not None:
                        summary["errors"].append(f"{res['slug']}: {res['error']}")
                        summary["skipped"] += 1
                        source_errors += 1
                    counted.add(future)
                    # Position counts completed SOURCES: a document is one job
                    # however many internal chunks it took (#311).
                    pos = f"[{completed}/{total}]"
                    n_chunks = int(res.get("chunks") or 1)
                    chunk_note = f" ({n_chunks} chunks)" if n_chunks > 1 else ""
                    for name in res["written"]:
                        # G-08 (#294): clean separator so slugs with spaces
                        # don't break awk/sed parsing. See G-20/#306 for the
                        # batched summary emitted after the drain.
                        print(f"  {pos} synthesized: {res['project']} → {name}{chunk_note}")
                    for name in res["protected_pages"]:
                        print(
                            f"  {pos} protected: {res['project']} → {name} "
                            "(kept real page; stub not written)"
                        )
                    if res["error"] is not None:
                        print(f"  {pos} error: {res['slug']}: {res['error']}")
                if res["error"] is None:
                    _record_source(res)
                handled.add(future)
                if res.get("configuration_error") and stop_reason is None:
                    _stop("configuration")
                    return True
                return False

            def _drain_results() -> None:
                pending = [f for f in futures if f not in handled and not f.cancelled()]
                for future in as_completed(pending):
                    if _apply_result(future):
                        return

            try:
                while any(f not in handled and not f.cancelled() for f in futures):
                    try:
                        _drain_results()
                    except KeyboardInterrupt:
                        # A second Ctrl+C while waiting abandons the drain.
                        if stop_reason is not None:
                            raise
                        _stop("interrupt")
                # Safety net after the drain: a source whose pages landed but
                # whose state entry is missing is recorded now.
                for future in futures:
                    if future.cancelled() or not future.done():
                        continue
                    res = future.result()
                    if (
                        not res["deferred"]
                        and str(res["rel"]) not in recorded
                        and _landed_on_disk(res, sources_out)
                    ):
                        _record_source(res)
            except BaseException:
                # Any other escape from the drain abandons the queue — an
                # OSError saving state, a closed stdout, a repeated Ctrl+C.
                # Leaving it to the executor's `__exit__` would instead run
                # every remaining page through the backend, at full provider
                # cost, before the traceback ever surfaced. Queued pages are
                # dropped, and the backend kills the child processes of the
                # pages still running so the run ends promptly; a killed page
                # fails, so it is not recorded below.
                pool.shutdown(wait=False, cancel_futures=True)
                _kill_in_flight(backend)
                _record_abandoned_pages(futures, state, state_file, sources_out)
                raise
        # Deferred = queued sources that neither landed nor failed.
        summary["deferred"] = total - summary["synthesized"] - source_errors
        if stop_reason is not None:
            print(f"{summary['deferred']} source(s) deferred to the next run.")

    # G-20 (#306): emit ONE summary log entry per invocation, not one
    # per page. Includes project counts + error count. The old per-page
    # entries flooded wiki/log.md (60+ lines per run).
    if summary["synthesized"] > 0 or summary["errors"] or stop_reason is not None:
        projects_touched: dict[str, int] = {}
        for it in new_items:
            projects_touched[it["project"]] = projects_touched.get(it["project"], 0) + 1
        title = f"{summary['synthesized']} sessions across {len(projects_touched)} projects"
        if stop_reason is not None:
            cause = {
                "interrupt": "interrupted",
                "usage_limit": "backend usage limit",
                "configuration": "backend configuration",
            }[stop_reason]
            title += f" — stopped early ({cause})"
        # The entry belongs to the wiki whose pages this run wrote, which is
        # the one `sources_out` points into — the same directory the index
        # rebuild below reconciles. Callers that scope a run to a vault pass
        # `wiki_sources_dir` and nothing else, so deriving the log from it is
        # what keeps a vault's history inside that vault.
        _append_log(
            title,
            log_path=log_path or (sources_out.parent / "log.md"),
            operation="synthesize",
            details={
                "processed": _format_producer_breakdown(producers) or summary["synthesized"],
                "created": sorted(projects_touched.keys()),
                "errors": summary["errors"],
                "deferred": summary["deferred"],
            },
        )

    _save_state(state, state_file)
    refresh_synth_pending(
        raw_dir=raw_dir,
        docs_dir=docs_dir,
        wiki_sources_dir=wiki_sources_dir,
        state_file=state_file,
        include_subagents=include_subagents,
        backend=backend,
    )

    # G-09 (#295): rebuild wiki/index.md so lint's index_sync rule
    # passes on fresh synthesized corpora. Synthesize is authoritative
    # for `## Sources` — the index reflects whatever's on disk now.
    # #arch-m7 (#619): gate behind a "did anything actually change?"
    # check. The index rebuild walks the entire wiki + parses every
    # frontmatter; on a 5k-page corpus that's seconds. Skip when zero
    # pages were synthesized in this pass.
    if summary.get("synthesized", 0) > 0:
        try:
            _rebuild_index(sources_out.parent)
        except (OSError, ValueError, RuntimeError) as e:
            summary["errors"].append(f"index rebuild: {e}")

    take_usage = getattr(backend, "take_usage", None)
    if callable(take_usage):
        tokens, cost_usd = take_usage()
        if tokens is not None:
            summary["tokens"] = tokens
        if cost_usd is not None:
            summary["cost_usd"] = cost_usd

    return summary
