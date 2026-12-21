"""Tests for the 11 lint rules (v1.0, #155)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from llmwiki.cli import build_parser
from llmwiki.contradictions import NOT_CHECKED_SENTENCE
from llmwiki.lint import (
    REGISTRY,
    LintOptions,
    UnknownRuleError,
    load_pages,
    rules,  # noqa: F401
    run_all,
    summarize,
)
from llmwiki.lint.rules import (
    ClaimVerification,
    ContentFreshness,
    ContradictionDetection,
    DuplicateDetection,
    FrontmatterCompleteness,
    FrontmatterValidity,
    IndexSync,
    LinkIntegrity,
    OrphanDetection,
    ProvenanceIntegrity,
    StaleCandidates,
    SummaryAccuracy,
    _normalise_tool_counts_keys,
    _normalise_tools_used,
    _resolve_index_href,
)
from tests.support.freshness import fresh_last_updated

# ─── Fixtures ──────────────────────────────────────────────────────────


def _mk_page(meta: dict, body: str) -> dict:
    fm = "---\n" + "\n".join(f"{k}: {v}" for k, v in meta.items()) + "\n---\n"
    text = fm + body
    return {"path": Path("x"), "rel": "x.md", "text": text, "meta": meta, "body": body}


# ─── Registry ──────────────────────────────────────────────────────────


def test_all_22_rules_registered():
    # 10 v1.0 + stale_candidates (v1.1 #51)
    # + tags_topics_convention (G-16 · #302) + stale_reference_detection (G-17 · #303)
    # + frontmatter_count_consistency (issues.md #2)
    # + tools_consistency (issues.md #4)
    # + stub_source_pages (#24)
    # + provenance_integrity (#122)
    # + page_findability / title_ambiguity / search_consistency (#197)
    # + hollow_curated_pages (#248 amendment)
    # + duplicate_page_pairs (#365 / #418)
    # cache_tier_consistency removed (cache_tiers module deleted)
    # entity_consistency removed (#102 — entity-type taxonomy dropped)
    assert len(REGISTRY) == 22


def test_registered_rule_names():
    expected = {
        "frontmatter_completeness",
        "frontmatter_validity",
        "link_integrity",
        "orphan_detection",
        "content_freshness",
        "duplicate_detection",
        "index_sync",
        "contradiction_detection",
        "claim_verification",
        "summary_accuracy",
        "stale_candidates",             # v1.1 (#51)
        "tags_topics_convention",       # G-16 · #302
        "stale_reference_detection",    # G-17 · #303
        "frontmatter_count_consistency", # issues.md #2
        "tools_consistency",             # issues.md #4
        "stub_source_pages",             # #24
        "provenance_integrity",          # #122
        "page_findability",              # #197
        "title_ambiguity",               # #197
        "search_consistency",            # #197
        "hollow_curated_pages",          # #248 amendment
        "duplicate_page_pairs",          # #365 / #418
    }
    assert set(REGISTRY.keys()) == expected


def test_entity_consistency_rule_is_gone():
    assert "entity_consistency" not in REGISTRY


# ─── Unknown rule names fail loudly (#102) ────────────────────────────


def test_run_all_rejects_unknown_rule_name():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity"}, "")}
    with pytest.raises(UnknownRuleError) as excinfo:
        run_all(pages, selected=["entity_consistency"])
    msg = str(excinfo.value)
    assert "entity_consistency" in msg
    assert "frontmatter_validity" in msg  # lists the valid rules


def test_run_all_rejects_unknown_name_mixed_with_valid_one():
    """A typo alongside a real rule must not pass silently."""
    pages = {"a.md": _mk_page({"title": "A", "type": "entity"}, "")}
    with pytest.raises(UnknownRuleError):
        run_all(pages, selected=["frontmatter_validity", "no_such_rule"])


def test_run_all_accepts_known_rule_names():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity"}, "")}
    assert run_all(pages, selected=["frontmatter_validity"]) == []


def _tmp_wiki(tmp_path: Path) -> Path:
    wiki = tmp_path / "wiki"
    (wiki / "entities").mkdir(parents=True)
    (wiki / "entities" / "Foo.md").write_text(
        "---\ntitle: Foo\ntype: entity\n---\n\nBody.\n", encoding="utf-8"
    )
    return wiki


def test_cli_lint_exits_non_zero_on_unknown_rule(tmp_path: Path, capsys):
    from llmwiki.cli import build_parser  # noqa: PLC0415 — CLI import kept local to the test

    wiki = _tmp_wiki(tmp_path)
    args = build_parser().parse_args(
        ["lint", "--wiki-dir", str(wiki), "--rules", "entity_consistency"]
    )
    rc = args.func(args)
    err = capsys.readouterr().err
    assert rc != 0
    assert "entity_consistency" in err
    assert "frontmatter_validity" in err  # lists the valid rules


def test_cli_lint_accepts_a_known_rule(tmp_path: Path):
    from llmwiki.cli import build_parser  # noqa: PLC0415 — CLI import kept local to the test

    wiki = _tmp_wiki(tmp_path)
    args = build_parser().parse_args(
        ["lint", "--wiki-dir", str(wiki), "--rules", "frontmatter_validity"]
    )
    assert args.func(args) == 0


# ─── 11. StaleCandidates — regression for Path import (#51 follow-up) ─


def test_stale_candidates_rule_runs_without_nameerror(tmp_path: Path):
    """Regression: the rule referenced `Path` without importing it, so
    running it against any real page raised NameError (discovered when
    the GH Actions seeded-wiki job failed). Keep this test — if the
    import is dropped again it reproduces immediately.
    """

    # Build one page that looks like it came from load_pages()
    wiki = tmp_path / "wiki"
    (wiki / "entities").mkdir(parents=True)
    entity = wiki / "entities" / "Sample.md"
    entity.write_text(
        "---\ntitle: Sample\ntype: entity\n---\n\nBody.\n", encoding="utf-8"
    )
    pages = {
        "entities/Sample.md": {
            "path": entity,
            "rel": "entities/Sample.md",
            "text": entity.read_text(encoding="utf-8"),
            "meta": {"title": "Sample", "type": "entity"},
            "body": "Body.\n",
        }
    }
    # Should return an empty list (no candidates seeded) instead of raising.
    assert StaleCandidates().run(pages) == []


# ─── 1. FrontmatterCompleteness ──────────────────────────────────────


def test_completeness_happy_path():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity"}, "")}
    issues = FrontmatterCompleteness().run(pages)
    assert issues == []


def test_completeness_missing_fields():
    pages = {"a.md": _mk_page({"title": "A"}, "")}
    issues = FrontmatterCompleteness().run(pages)
    assert len(issues) == 1
    assert "missing" in issues[0]["message"]


def test_completeness_empty_frontmatter():
    pages = {"a.md": _mk_page({}, "")}
    issues = FrontmatterCompleteness().run(pages)
    assert len(issues) == 1


def test_completeness_exempts_system_files():
    """Nav/system files don't need title/type."""
    pages = {
        "index.md": _mk_page({}, ""),
        "log.md": _mk_page({}, ""),
        "overview.md": _mk_page({}, ""),
        "hints.md": _mk_page({}, ""),
        "hot.md": _mk_page({}, ""),
        "MEMORY.md": _mk_page({}, ""),
        "SOUL.md": _mk_page({}, ""),
        "CRITICAL_FACTS.md": _mk_page({}, ""),
        "dashboard.md": _mk_page({}, ""),
    }
    issues = FrontmatterCompleteness().run(pages)
    assert issues == []


def test_completeness_exempts_context_stubs():
    """_context.md stubs don't need title/type."""
    pages = {
        "sources/_context.md": _mk_page({}, ""),
        "entities/_context.md": _mk_page({}, ""),
    }
    issues = FrontmatterCompleteness().run(pages)
    assert issues == []


def test_completeness_still_flags_regular_pages():
    """Non-system pages still need title/type."""
    pages = {
        "entities/Foo.md": _mk_page({}, ""),
        "index.md": _mk_page({}, ""),  # exempt
    }
    issues = FrontmatterCompleteness().run(pages)
    assert len(issues) == 1
    assert issues[0]["page"] == "entities/Foo.md"


# ─── 2. FrontmatterValidity ──────────────────────────────────────────


def test_validity_good_values():
    pages = {"a.md": _mk_page({
        "title": "A", "type": "entity", "lifecycle": "draft",
        "entity_type": "tool", "confidence": "0.8"
    }, "")}
    issues = FrontmatterValidity().run(pages)
    assert issues == []


def test_validity_accepts_project_type():
    """#102 R3: `project` is a first-class page kind, not an entity subtype."""
    pages = {"projects/alpha.md": _mk_page({"title": "alpha", "type": "project"}, "")}
    assert FrontmatterValidity().run(pages) == []


def test_validity_bad_type():
    pages = {"a.md": _mk_page({"title": "A", "type": "dinosaur"}, "")}
    issues = FrontmatterValidity().run(pages)
    assert any("invalid type" in i["message"] for i in issues)


def test_validity_bad_lifecycle():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity",
                                "lifecycle": "bogus"}, "")}
    issues = FrontmatterValidity().run(pages)
    assert any("invalid lifecycle" in i["message"] for i in issues)


def test_validity_ignores_arbitrary_entity_type():
    """#102: `entity_type` is no longer a checked taxonomy — any leftover
    value on an existing page must lint clean."""
    pages = {"a.md": _mk_page({"title": "A", "type": "entity",
                                "entity_type": "banana"}, "")}
    assert FrontmatterValidity().run(pages) == []


def test_validity_ignores_unknown_entity_type_value():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity",
                                "entity_type": "unknown"}, "")}
    assert FrontmatterValidity().run(pages) == []


def test_validity_entity_page_without_entity_type_is_clean():
    pages = {"entities/Foo.md": _mk_page({"title": "Foo", "type": "entity"}, "")}
    assert FrontmatterValidity().run(pages) == []


def test_validity_confidence_out_of_range():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity",
                                "confidence": "1.5"}, "")}
    issues = FrontmatterValidity().run(pages)
    assert any("out of range" in i["message"] for i in issues)


def test_validity_confidence_not_numeric():
    pages = {"a.md": _mk_page({"title": "A", "type": "entity",
                                "confidence": "high"}, "")}
    issues = FrontmatterValidity().run(pages)
    assert any("not numeric" in i["message"] for i in issues)


# ─── 3. LinkIntegrity ────────────────────────────────────────────────


def _link_rule(min_refs: int = 1) -> LinkIntegrity:
    """``LinkIntegrity`` pinned to an explicit significance threshold (#150).

    At the stock threshold a target named by a *single* source fixture page
    sits inside the harvest's decline band and reports nothing — that is the
    feature. Tests about *resolution* whose fixture is shaped that way pin
    ``min_refs=1`` so they keep testing resolution; a fixture no source page
    names needs no pin, because the zero case is reported at every threshold.
    The threshold itself is covered in ``tests/test_lint_min_refs.py``.
    """
    rule = LinkIntegrity()
    rule.options = LintOptions(min_refs=min_refs)
    return rule


def test_links_resolve():
    pages = {
        "entities/Foo.md": _mk_page({"title": "Foo"}, "See [[Bar]]"),
        "entities/Bar.md": _mk_page({"title": "Bar"}, ""),
    }
    issues = LinkIntegrity().run(pages)
    assert issues == []


def test_broken_link():
    # No source page names [[Nowhere]], so the harvest never saw it and the
    # threshold never excuses it — reported at the stock value (#150).
    pages = {
        "entities/Foo.md": _mk_page({"title": "Foo"}, "See [[Nowhere]]"),
    }
    issues = LinkIntegrity().run(pages)
    assert len(issues) == 1
    assert "Nowhere" in issues[0]["message"]


def test_link_with_anchor_resolves():
    pages = {
        "entities/Foo.md": _mk_page({"title": "Foo"}, "See [[Bar#section]]"),
        "entities/Bar.md": _mk_page({"title": "Bar"}, ""),
    }
    issues = LinkIntegrity().run(pages)
    assert issues == []


def test_link_alias_case_punct_resolves():
    """[[LLM-Wiki]] resolves to projects/llm-wiki.md via normalized slug."""
    pages = {
        "projects/llm-wiki.md": _mk_page({"title": "llm-wiki"}, ""),
        "sources/a.md": _mk_page({"title": "A"}, "See [[LLM-Wiki]] and [[LlmWiki]]"),
    }
    assert LinkIntegrity().run(pages) == []


def test_link_no_substring_alias():
    """[[kbbuilder]] must NOT silently match code-kbbuilder (no substring)."""
    pages = {
        "projects/code-kbbuilder.md": _mk_page({"title": "code-kbbuilder"}, ""),
        "sources/a.md": _mk_page({"title": "A"}, "See [[kbbuilder]]"),
    }
    issues = _link_rule().run(pages)
    assert len(issues) == 1
    assert "kbbuilder" in issues[0]["message"]


def test_link_integrity_resolves_merged_alias() -> None:  # @regression
    """#139: inbound [[Tailnet]] is valid when Tailscale lists Tailnet under Aliases."""
    # @layer: unit  # @spec: 139-candidates-merge-aliases
    pages = {
        "entities/Tailscale.md": _mk_page(
            {"title": "Tailscale"},
            "## Aliases\n\n- Tailnet — merged 2026-08-27 (2 source pages)\n",
        ),
        "sources/older.md": _mk_page(
            {"title": "Older"},
            "Session still links [[Tailnet]] after merge.\n",
        ),
    }
    assert LinkIntegrity().run(pages) == []


def test_link_integrity_still_flags_unlisted_alias_name() -> None:
    """#139 negative: only names under ## Aliases resolve — not fuzzy guesses."""
    # @layer: unit  # @spec: 139-candidates-merge-aliases
    pages = {
        "entities/Tailscale.md": _mk_page(
            {"title": "Tailscale"},
            "## Aliases\n\n- Tailnet — merged 2026-08-27\n",
        ),
        "sources/a.md": _mk_page({"title": "A"}, "See [[TailnetTypo]]"),
    }
    issues = _link_rule().run(pages)
    assert len(issues) == 1
    assert "TailnetTypo" in issues[0]["message"]


# ─── 4. OrphanDetection ──────────────────────────────────────────────


def test_orphan_found():
    pages = {
        "entities/Foo.md": _mk_page({"title": "Foo"}, "content"),
    }
    issues = OrphanDetection().run(pages)
    assert len(issues) == 1
    assert "orphan" in issues[0]["message"]


def test_non_orphan():
    pages = {
        "entities/Foo.md": _mk_page({"title": "Foo"}, "See [[Bar]]"),
        "entities/Bar.md": _mk_page({"title": "Bar"}, ""),
    }
    issues = OrphanDetection().run(pages)
    # Foo has no inbound, Bar has 1 inbound
    orphans = [i for i in issues if i["rule"] == "orphan_detection"]
    assert len(orphans) == 1
    assert "Foo" in orphans[0]["page"]


def test_nav_files_not_orphan_candidates():
    pages = {
        "index.md": _mk_page({"title": "Index"}, ""),
        "overview.md": _mk_page({"title": "Overview"}, ""),
    }
    issues = OrphanDetection().run(pages)
    assert issues == []  # nav files skipped


def test_index_markdown_link_clears_orphan():
    """A page listed only via index.md markdown href is not an orphan."""
    pages = {
        "index.md": _mk_page(
            {"title": "Index"},
            "## Sources\n- [Session](sources/proj/a.md)\n",
        ),
        "sources/proj/a.md": _mk_page({"title": "Session"}, "body"),
        "entities/Orphan.md": _mk_page({"title": "Orphan"}, "unlinked"),
    }
    issues = OrphanDetection().run(pages)
    orphan_pages = {i["page"] for i in issues}
    assert "sources/proj/a.md" not in orphan_pages
    assert "entities/Orphan.md" in orphan_pages


def test_orphan_detection_resolves_merged_alias() -> None:  # @regression
    """#139: survivor is not orphan when inbound links use merged-away alias."""
    # @layer: unit  # @spec: 139-candidates-merge-aliases
    pages = {
        "entities/Tailscale.md": _mk_page(
            {"title": "Tailscale"},
            "## Aliases\n\n- Tailnet — merged 2026-08-27 (2 source pages)\n",
        ),
        "sources/older.md": _mk_page(
            {"title": "Older"},
            "Session still links [[Tailnet]] after merge.\n",
        ),
    }
    issues = OrphanDetection().run(pages)
    orphan_pages = {i["page"] for i in issues if i["rule"] == "orphan_detection"}
    assert "entities/Tailscale.md" not in orphan_pages


# ─── 5. ContentFreshness ─────────────────────────────────────────────


def test_fresh_page():
    recent = (datetime.now(UTC) - timedelta(days=10)).strftime("%Y-%m-%d")
    pages = {"a.md": _mk_page({"title": "A", "last_updated": recent}, "")}
    issues = ContentFreshness().run(pages)
    assert issues == []


def test_stale_page():
    old = (datetime.now(UTC) - timedelta(days=100)).strftime("%Y-%m-%d")
    pages = {"a.md": _mk_page({"title": "A", "last_updated": old}, "")}
    issues = ContentFreshness().run(pages)
    assert len(issues) == 1
    assert "days ago" in issues[0]["message"]


def test_no_date_no_issue():
    pages = {"a.md": _mk_page({"title": "A"}, "")}
    issues = ContentFreshness().run(pages)
    assert issues == []


# ─── 6. DuplicateDetection ───────────────────────────────────────────


def test_no_duplicates():
    pages = {
        "a.md": _mk_page({"title": "Apple"}, ""),
        "b.md": _mk_page({"title": "Banana"}, ""),
    }
    issues = DuplicateDetection().run(pages)
    assert issues == []


def test_exact_duplicates():
    # G-11 (#297): rule now requires BOTH title AND body overlap AND same
    # project before flagging. Empty bodies are intentionally skipped to
    # avoid flooding reports on templated boilerplate files.
    shared_body = "Real duplicate content shared by both pages. " * 20
    pages = {
        "a.md": _mk_page(
            {"title": "Claude Code", "type": "source", "project": "proj"},
            shared_body,
        ),
        "b.md": _mk_page(
            {"title": "Claude Code", "type": "source", "project": "proj"},
            shared_body,
        ),
    }
    issues = DuplicateDetection().run(pages)
    assert len(issues) == 1


def test_similar_titles():
    # Same project + near-identical titles + highly-overlapping bodies.
    shared_body = "Claude Code CLI is a tool for building agents. " * 30
    pages = {
        "a.md": _mk_page(
            {"title": "Claude Code CLI", "type": "source", "project": "proj"},
            shared_body,
        ),
        "b.md": _mk_page(
            {"title": "Claude Code CLI!", "type": "source", "project": "proj"},
            shared_body + "!",
        ),
    }
    issues = DuplicateDetection().run(pages)
    assert len(issues) >= 1


# ─── 7. IndexSync ────────────────────────────────────────────────────


def test_index_listed_page_exists():
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Foo](entities/Foo.md)"),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    assert issues == []


def test_index_dead_link():
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Nonexistent](entities/Nope.md)"),
    }
    issues = IndexSync().run(pages)
    assert any("dead index link" in i["message"] for i in issues)


def test_index_missing_page():
    pages = {
        "index.md": _mk_page({"title": "Index"}, ""),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    assert any("not listed in index" in i["message"] for i in issues)


# ─── #411 — IndexSync href resolution edge cases ─────────────────────


def test_index_dot_slash_prefix_resolves():
    """Regression for #411: `./entities/Foo.md` happened to work via
    `lstrip('./')`. Keep the test so the new resolver still handles it."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Foo](./entities/Foo.md)"),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    assert all("dead index link" not in i["message"] for i in issues)


def test_index_anchor_resolves():
    """Regression for #411: `entities/Foo.md#section` was treated as a
    dead link because anchor wasn't stripped before the lookup."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Foo](entities/Foo.md#section)"),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    assert all("dead index link" not in i["message"] for i in issues)


def test_index_query_string_resolves():
    """Regression for #411: `entities/Foo.md?v=2` was a false positive."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Foo](entities/Foo.md?v=2)"),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    assert all("dead index link" not in i["message"] for i in issues)


def test_index_anchor_and_query_combined():
    """Both `#anchor` and `?query` together — both must be stripped."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Foo](entities/Foo.md?v=2#section)"),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    assert all("dead index link" not in i["message"] for i in issues)


def test_index_dotdot_collapse():
    """`../entities/Foo.md` from a hypothetical sub-index normalises by
    collapsing the `..`. Index.md is at root so leading `..` escapes
    and the resolver returns "" → href is silently dropped (treated
    as unresolvable, but the missing-page check would catch it)."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Foo](../entities/Foo.md)"),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    # The `..` escapes the wiki root so the resolver returns "" and
    # we don't even try to validate. The missing-page check still
    # surfaces "not listed" for entities/Foo.md, which is the correct
    # signal — the index author needs to fix the malformed href.
    assert any("not listed in index" in i["message"] for i in issues)


def test_index_external_links_still_skipped():
    """https://, http://, and mailto: URLs must not be resolved at all."""
    pages = {
        "index.md": _mk_page({"title": "Index"}, """
- [Anthropic](https://anthropic.com)
- [HTTP](http://example.com/foo)
- [Email](mailto:hi@example.com)
- [Foo](entities/Foo.md)
"""),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),
    }
    issues = IndexSync().run(pages)
    # Only entities/Foo.md is a real link and it resolves.
    assert all("dead index link" not in i["message"] for i in issues)


def test_index_dead_link_still_flagged_after_resolver():
    """Sanity: real dead links (target doesn't exist) still flag."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Nope](entities/DoesNotExist.md)"),
    }
    issues = IndexSync().run(pages)
    assert any("dead index link" in i["message"] for i in issues)


def test_index_dead_link_with_anchor_still_flagged():
    """Anchors don't help a non-existent page resolve."""
    pages = {
        "index.md": _mk_page({"title": "Index"},
                             "- [Nope](entities/DoesNotExist.md#section)"),
    }
    issues = IndexSync().run(pages)
    assert any("dead index link" in i["message"] for i in issues)


def test_resolve_index_href_unit():
    """Direct unit test for the href resolver covering the matrix."""
    assert _resolve_index_href("entities/Foo.md") == "entities/Foo.md"
    assert _resolve_index_href("./entities/Foo.md") == "entities/Foo.md"
    assert _resolve_index_href("entities/Foo.md#section") == "entities/Foo.md"
    assert _resolve_index_href("entities/Foo.md?v=2") == "entities/Foo.md"
    assert _resolve_index_href("entities/Foo.md?v=2#section") == "entities/Foo.md"
    assert _resolve_index_href("a/b/../c.md") == "a/c.md"
    assert _resolve_index_href("../escapes.md") == ""  # escapes root
    assert _resolve_index_href("") == ""
    assert _resolve_index_href("#anchor-only") == ""
    assert _resolve_index_href("./") == ""
    # Nested current-dir references collapse.
    assert _resolve_index_href("./a/./b.md") == "a/b.md"


# ─── 8-10. Structural contradiction / claim / summary rules (#72) ────


def _source(body: str) -> dict:
    return _mk_page({"title": "S", "type": "source"}, body)


def _contradictions(text: str) -> str:
    return f"## Summary\nS.\n\n## Contradictions\n{text}\n\n## Connections\n- [[A]]\n"


def test_contradiction_empty_page_is_clean():
    pages = {"a.md": _mk_page({"title": "A"}, "")}
    assert ContradictionDetection().run(pages) == []


@pytest.mark.parametrize("text", [
    NOT_CHECKED_SENTENCE,
    f"- {NOT_CHECKED_SENTENCE}",
    f"* {NOT_CHECKED_SENTENCE}",
    f"+ {NOT_CHECKED_SENTENCE}",
    f"  {NOT_CHECKED_SENTENCE}  ",
])
def test_contradiction_fixed_sentence_is_clean(text: str):
    pages = {
        "sources/s.md": _source(_contradictions(text)),
        "entities/A.md": _mk_page({"title": "A", "type": "entity"}, _contradictions(text)),
    }
    assert ContradictionDetection().run(pages) == []


@pytest.mark.parametrize("heading", ["##\tContradictions", "## contradictions", "##  CONTRADICTIONS"])
def test_contradiction_heading_spacing_and_case_match_synth(heading: str):
    pages = {"sources/s.md": _source(f"## Summary\nS.\n\n{heading}\n{NOT_CHECKED_SENTENCE}\n")}
    assert ContradictionDetection().run(pages) == []


def test_contradiction_heading_inside_code_fence_is_not_a_section():
    body = f"## Summary\n\n```md\n## Contradictions\n{NOT_CHECKED_SENTENCE}\n```\n"
    [issue] = ContradictionDetection().run({"sources/s.md": _source(body)})
    assert issue["message"].startswith("1 source page(s) missing ## Contradictions, 0 page(s) to review")


def test_contradiction_missing_on_source_page_is_counted():
    pages = {"sources/s.md": _source("## Summary\nS.\n")}
    [issue] = ContradictionDetection().run(pages)
    assert issue["message"].startswith("1 source page(s) missing ## Contradictions, 0 page(s) to review")
    assert "sources/s.md" in issue["message"]


def test_contradiction_empty_section_on_source_page_counts_as_missing():
    pages = {"sources/s.md": _source("## Contradictions\n\n## Connections\n- [[A]]\n")}
    [issue] = ContradictionDetection().run(pages)
    assert issue["message"].startswith("1 source page(s) missing")


@pytest.mark.parametrize("text", [
    "None identified.",
    "- Contradicts [[Other]] on the default port: this source says 8080, Other says 80.",
    f"{NOT_CHECKED_SENTENCE} Extra words.",
    f"- {NOT_CHECKED_SENTENCE}\n- Contradicts [[Other]] on X.",
    "- - " + NOT_CHECKED_SENTENCE,
])
def test_contradiction_other_body_is_counted_for_review(text: str):
    pages = {
        "sources/s.md": _source(_contradictions(text)),
        "entities/A.md": _mk_page({"title": "A", "type": "entity"}, _contradictions(text)),
    }
    [issue] = ContradictionDetection().run(pages)
    assert issue["message"].startswith("0 source page(s) missing ## Contradictions, 2 page(s) to review")
    assert "entities/A.md, sources/s.md" in issue["message"]


def test_contradiction_non_source_page_without_section_is_not_counted():
    pages = {
        "entities/A.md": _mk_page({"title": "A", "type": "entity"}, "## Key Facts\n- F\n"),
        "untyped.md": _mk_page({"title": "U"}, "Body.\n"),
    }
    assert ContradictionDetection().run(pages) == []


@pytest.mark.parametrize("body", [
    "<!-- llmwiki-pending: synth -->\n",
    "Auto-synthesized from session x.\n\n## Contradictions\nNone identified.\n",
])
def test_contradiction_skips_stub_source_pages(body: str):
    pages = {"sources/stub.md": _source(body)}
    assert ContradictionDetection().run(pages) == []


def test_contradiction_emits_one_info_summary_for_many_pages():
    pages = {f"sources/s{i}.md": _source("## Summary\nS.\n") for i in range(7)}
    pages["entities/A.md"] = _mk_page(
        {"title": "A", "type": "entity"}, _contradictions("- A says X, B says Y.")
    )
    issues = ContradictionDetection().run(pages)
    assert len(issues) == 1
    [issue] = issues
    assert issue["severity"] == "info"
    assert issue["rule"] == "contradiction_detection"
    assert issue["message"].startswith("7 source page(s) missing ## Contradictions, 1 page(s) to review")
    assert issue["message"].endswith("and 3 more")


def test_cli_fail_on_warnings_passes_with_only_the_contradiction_note(tmp_path: Path, capsys):
    wiki = tmp_path / "wiki"
    (wiki / "entities").mkdir(parents=True)
    (wiki / "entities" / "Foo.md").write_text(
        f'---\ntitle: "Foo"\ntype: entity\ntags: []\nsources: []\n'
        f"last_updated: {fresh_last_updated()}\n---\n\n# Foo\n\n"
        "## Contradictions\n- Contradicts an earlier note on X.\n",
        encoding="utf-8",
    )
    args = build_parser().parse_args(
        ["lint", "--wiki-dir", str(wiki), "--json", "--fail-on-warnings"]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    blocking = [i for i in payload["issues"] if i["severity"] != "info"]
    assert blocking == []
    notes = [i for i in payload["issues"] if i["rule"] == "contradiction_detection"]
    assert [n["severity"] for n in notes] == ["info"]
    assert "entities/Foo.md" in notes[0]["message"]


def test_claim_verification_no_claims_is_clean():
    pages = {"a.md": _mk_page({"title": "A"}, "")}
    assert ClaimVerification().run(pages) == []


def test_claim_verification_detects_unsourced():
    pages = {
        "entities/Foo.md": _mk_page(
            {"title": "Foo", "type": "entity"},
            "## Key Facts\n- Some claim with no source\n",
        ),
    }
    issues = ClaimVerification().run(pages)
    assert len(issues) == 1


def test_claim_verification_covers_project_pages():
    """#102 R3: project pages are claim-checked like entities and concepts."""
    pages = {
        "projects/alpha.md": _mk_page(
            {"title": "alpha", "type": "project"},
            "## Key Facts\n- Some claim with no source\n",
        ),
    }
    issues = ClaimVerification().run(pages)
    assert [i["page"] for i in issues] == ["projects/alpha.md"]


def test_claim_verification_sourced_project_page_is_clean():
    pages = {
        "projects/alpha.md": _mk_page(
            {"title": "alpha", "type": "project"},
            "## Key Facts\n- Claim\n\n## Sessions\n- [[s]]\n",
        ),
    }
    assert ClaimVerification().run(pages) == []


def test_summary_accuracy_missing_field_is_clean():
    pages = {"a.md": _mk_page({"title": "A"}, "")}
    assert SummaryAccuracy().run(pages) == []


def test_summary_accuracy_empty_summary():
    pages = {"a.md": _mk_page({"title": "A", "summary": ""}, "")}
    issues = SummaryAccuracy().run(pages)
    assert len(issues) == 1
    assert "empty" in issues[0]["message"]


# ─── Runner ──────────────────────────────────────────────────────────


def test_run_all_includes_structural_former_llm_rules():
    pages = {
        "index.md": _mk_page({"title": "Index"}, ""),
        "entities/Foo.md": _mk_page({"title": "Foo"}, ""),  # missing type
        "a.md": _mk_page(
            {"title": "A"},
            "## Contradictions\n- Real conflict between sources\n",
        ),
    }
    issues = run_all(pages)
    rule_names = {i["rule"] for i in issues}
    assert "frontmatter_completeness" in rule_names
    [note] = [i for i in issues if i["rule"] == "contradiction_detection"]
    assert note["severity"] == "info"


def test_run_all_ignores_legacy_include_llm_kwarg():
    """#72 removed the gate; old callers passing include_llm= must not error."""
    pages = {"a.md": _mk_page({"title": "A", "type": "entity"}, "")}
    issues = run_all(pages, include_llm=True)  # type: ignore[call-arg]
    assert isinstance(issues, list)


def test_run_all_selected():
    pages = {"a.md": _mk_page({"title": "A"}, "")}
    issues = run_all(pages, selected=["frontmatter_completeness"])
    rule_names = {i["rule"] for i in issues}
    assert rule_names == {"frontmatter_completeness"}


def test_summarize():
    issues = [
        {"severity": "error", "rule": "r1", "page": "p", "message": "m"},
        {"severity": "error", "rule": "r2", "page": "p", "message": "m"},
        {"severity": "warning", "rule": "r3", "page": "p", "message": "m"},
    ]
    summary = summarize(issues)
    assert summary == {"error": 2, "warning": 1}


# ─── load_pages ──────────────────────────────────────────────────────


def test_load_pages_empty_dir(tmp_path: Path):
    assert load_pages(tmp_path) == {}


def test_load_pages_missing_dir():
    assert load_pages(Path("/nonexistent/dir")) == {}


def test_load_pages_reads_markdown(tmp_path: Path):
    (tmp_path / "entities").mkdir()
    (tmp_path / "entities" / "Foo.md").write_text(
        '---\ntitle: "Foo"\ntype: entity\n---\n\n# Foo\n', encoding="utf-8"
    )
    pages = load_pages(tmp_path)
    assert "entities/Foo.md" in pages
    assert pages["entities/Foo.md"]["meta"]["title"] == "Foo"
    assert pages["entities/Foo.md"]["meta"]["type"] == "entity"


def test_load_pages_skips_archive(tmp_path: Path):
    """``wiki/archive/`` holds demoted and discarded pages — history, not
    the trusted layer. Linting it re-reports issues the reviewer already
    resolved, and its slugs pollute the resolvable-page set.
    """
    (tmp_path / "entities").mkdir()
    (tmp_path / "entities" / "Foo.md").write_text(
        '---\ntitle: "Foo"\ntype: entity\n---\n\n# Foo\n', encoding="utf-8"
    )
    archived = tmp_path / "archive" / "candidates" / "2026-08-01T13-22-06"
    archived.mkdir(parents=True)
    (archived / "Bogus.md").write_text(
        '---\ntitle: "Bogus"\ntype: entity\n---\n\n# Bogus\n', encoding="utf-8"
    )

    pages = load_pages(tmp_path)

    assert "entities/Foo.md" in pages
    assert not [rel for rel in pages if rel.startswith("archive")]


def test_discarded_candidate_stops_resolving_wikilinks(tmp_path: Path):
    """Regression: ``candidates discard`` moves a stub into ``archive/``,
    but the archived copy stayed in the linted page set — so every
    ``[[Bogus]]`` that justified the candidate kept resolving and
    link_integrity under-reported the real broken-link backlog.
    """
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "s1.md").write_text(
        '---\ntitle: "S1"\ntype: source\n---\n\nSee [[Bogus]].\n', encoding="utf-8"
    )
    archived = tmp_path / "archive" / "candidates" / "2026-08-01T13-22-06"
    archived.mkdir(parents=True)
    (archived / "Bogus.md").write_text(
        '---\ntitle: "Bogus"\ntype: entity\n---\n\n# Bogus\n', encoding="utf-8"
    )

    issues = _link_rule().run(load_pages(tmp_path))

    assert [i["message"] for i in issues] == ["broken wikilink [[Bogus]]"]


# ─── frontmatter_count_consistency (issues.md #2) ───────────────────────


def test_count_consistency_flags_inflated_user_messages():
    body = "### Turn 1 — User\nhi\n\n### Turn 2 — User\nhello\n"
    page = _mk_page(
        {"title": "s", "type": "source", "user_messages": 6, "turn_count": 6,
         "tool_calls": 0},
        body,
    )
    issues = run_all({"sources/s.md": page},
                     selected=["frontmatter_count_consistency"])
    messages = {i["message"] for i in issues}
    assert any("user_messages=6 but body has 2" in m for m in messages)
    assert any("turn_count=6 but body has 2" in m for m in messages)


def test_count_consistency_passes_when_counts_match():
    body = "### Turn 1 — User\nhi\n- `Bash`: ls\n- `Write`: /tmp/x\n"
    page = _mk_page(
        {"title": "s", "type": "source", "user_messages": 1, "turn_count": 1,
         "tool_calls": 2},
        body,
    )
    issues = run_all({"sources/s.md": page},
                     selected=["frontmatter_count_consistency"])
    assert issues == []


def test_count_consistency_skips_non_source_pages():
    body = "### Turn 1 — User\nhi\n"
    page = _mk_page(
        {"title": "e", "type": "entity", "user_messages": 99},
        body,
    )
    issues = run_all({"entities/e.md": page},
                     selected=["frontmatter_count_consistency"])
    assert issues == []


# ─── tools_consistency (issues.md #4) ────────────────────────────────────


def test_tools_consistency_flags_missing_tool_count_entry():
    body = "# s"
    page = _mk_page(
        {
            "title": "s", "type": "source",
            "tools_used": "[Read, Write, Grep]",
            "tool_counts": '{"Read": 1, "Write": 2}',
        },
        body,
    )
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert any("['Grep']" in i["message"] for i in issues)


def test_tools_consistency_passes_when_sets_match():
    body = "# s"
    page = _mk_page(
        {
            "title": "s", "type": "source",
            "tools_used": "[Read, Write]",
            "tool_counts": '{"Read": 1, "Write": 2}',
        },
        body,
    )
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert issues == []


def test_tools_consistency_flags_extra_tool_count_key():
    """The reverse direction — tool_counts has a key that tools_used omits."""
    body = "# s"
    page = _mk_page(
        {
            "title": "s", "type": "source",
            "tools_used": "[Read]",
            "tool_counts": '{"Read": 1, "Bash": 3}',
        },
        body,
    )
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert any("['Bash']" in i["message"] for i in issues)


# ─── #410 — tools_used type-coercion (regression for the TypeError) ──


def test_tools_consistency_handles_list_tools_used():
    """Regression for #410: when frontmatter is parsed by `_frontmatter.py`'s
    inline-list path, `tools_used` comes back as a real Python list, not a
    string. Old code did `re.search(regex, list)` and raised TypeError —
    silently aborting the whole rule."""
    body = "# s"
    page = _mk_page({}, body)
    page["meta"] = {
        "title": "s", "type": "source",
        "tools_used": ["Read", "Write", "Grep"],  # list, not str
        "tool_counts": '{"Read": 1, "Write": 2}',
    }
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert any("['Grep']" in i["message"] for i in issues), (
        f"list-typed tools_used didn't surface the missing-key warning: {issues}"
    )


def test_tools_consistency_handles_quoted_list_elements():
    """tools_used: [\"Read\", \"Write\"] — quoted elements get unquoted."""
    body = "# s"
    page = _mk_page({}, body)
    page["meta"] = {
        "title": "s", "type": "source",
        "tools_used": ['"Read"', '"Write"'],
        "tool_counts": '{"Read": 1, "Write": 2}',
    }
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert issues == [], (
        f"quoted list elements caused false positives: {issues}"
    )


def test_tools_consistency_handles_empty_list():
    """tools_used: [] should be treated like tools_used missing."""
    body = "# s"
    page = _mk_page({}, body)
    page["meta"] = {
        "title": "s", "type": "source",
        "tools_used": [],
        "tool_counts": '{"Read": 1}',
    }
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert issues == []


def test_tools_consistency_handles_dict_tool_counts():
    """tool_counts can be a real dict (after JSON parsing) — must work."""
    body = "# s"
    page = _mk_page({}, body)
    page["meta"] = {
        "title": "s", "type": "source",
        "tools_used": ["Read", "Write"],
        "tool_counts": {"Read": 1, "Write": 2, "Bash": 3},
    }
    issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
    assert any("['Bash']" in i["message"] for i in issues)


def test_tools_consistency_skips_unsupported_types():
    """Numbers, bools, dicts in tools_used → silently skip (not crash)."""
    for hostile in [42, True, {"unexpected": "shape"}]:
        page = _mk_page({}, "# s")
        page["meta"] = {
            "title": "s", "type": "source",
            "tools_used": hostile,
            "tool_counts": '{"Read": 1}',
        }
        # Must not raise.
        issues = run_all({"sources/s.md": page}, selected=["tools_consistency"])
        # And must not flag — we have no idea what to compare against.
        assert issues == [], (
            f"unsupported tools_used={hostile!r} produced spurious issue: {issues}"
        )


def test_tools_consistency_unit_normalise_tools_used():
    """Direct unit test for the helper — covers the type matrix in one shot."""
    assert _normalise_tools_used(None) == set()
    assert _normalise_tools_used("") == set()
    assert _normalise_tools_used([]) == set()
    assert _normalise_tools_used(["Read", "Write"]) == {"Read", "Write"}
    assert _normalise_tools_used(['"Read"', "'Write'"]) == {"Read", "Write"}
    assert _normalise_tools_used("[Read, Write]") == {"Read", "Write"}
    assert _normalise_tools_used('["Read", "Write"]') == {"Read", "Write"}
    assert _normalise_tools_used("not a list") == set()
    assert _normalise_tools_used(42) == set()
    assert _normalise_tools_used(True) == set()
    assert _normalise_tools_used({"unexpected": "shape"}) == set()


def test_tools_consistency_unit_normalise_tool_counts_keys():
    assert _normalise_tool_counts_keys(None) == set()
    assert _normalise_tool_counts_keys("") == set()
    assert _normalise_tool_counts_keys({}) == set()
    assert _normalise_tool_counts_keys({"Read": 1}) == {"Read"}
    assert _normalise_tool_counts_keys('{"Read": 1, "Write": 2}') == {"Read", "Write"}
    assert _normalise_tool_counts_keys(42) == set()


# ─── provenance_integrity (#122) ─────────────────────────────────────


def _prov_vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    (vault / "wiki").mkdir(parents=True)
    (vault / "raw" / "sessions").mkdir(parents=True)
    return vault


def test_provenance_integrity_silent_on_clean_chain(tmp_path: Path):
    vault = _prov_vault(tmp_path)
    (vault / "raw" / "sessions" / "good.md").write_text(
        "---\ntitle: Raw\n---\n\nx\n", encoding="utf-8"
    )
    src = vault / "wiki" / "sources" / "good.md"
    src.parent.mkdir(parents=True)
    src.write_text(
        "---\ntitle: Good\ntype: source\n"
        "source_file: raw/sessions/good.md\n---\n\n## Summary\nok\n",
        encoding="utf-8",
    )
    ent = vault / "wiki" / "entities" / "Demo.md"
    ent.parent.mkdir(parents=True)
    ent.write_text(
        "---\ntitle: Demo\ntype: entity\nsources: [good]\n---\n\n# Demo\n",
        encoding="utf-8",
    )
    pages = load_pages(vault / "wiki")
    issues = ProvenanceIntegrity().run(pages)
    assert issues == []


def test_provenance_integrity_flags_missing_source_slug(tmp_path: Path):
    vault = _prov_vault(tmp_path)
    ent = vault / "wiki" / "entities" / "Orphan.md"
    ent.parent.mkdir(parents=True)
    ent.write_text(
        "---\ntitle: Orphan\ntype: entity\nsources: [gone-slug]\n---\n\n# Orphan\n",
        encoding="utf-8",
    )
    pages = load_pages(vault / "wiki")
    issues = ProvenanceIntegrity().run(pages)
    assert len(issues) == 1
    assert issues[0]["rule"] == "provenance_integrity"
    assert issues[0]["severity"] == "error"
    assert issues[0]["page"] == "entities/Orphan.md"
    assert "gone-slug" in issues[0]["message"]
    assert "sources:" in issues[0]["message"]
    assert "llmwiki trace" in issues[0]["message"]


def test_provenance_integrity_flags_missing_raw(tmp_path: Path):
    vault = _prov_vault(tmp_path)
    src = vault / "wiki" / "sources" / "dangling.md"
    src.parent.mkdir(parents=True)
    src.write_text(
        "---\ntitle: Dangling\ntype: source\n"
        "source_file: raw/sessions/does-not-exist.md\n---\n\n## Summary\nx\n",
        encoding="utf-8",
    )
    pages = load_pages(vault / "wiki")
    issues = ProvenanceIntegrity().run(pages)
    assert len(issues) == 1
    assert issues[0]["severity"] == "error"
    assert "does-not-exist.md" in issues[0]["message"]
    assert "raw" in issues[0]["message"]
    assert "llmwiki trace" in issues[0]["message"]
    assert "migrate broken-provenance" in issues[0]["message"]
    assert "doctor" not in issues[0]["message"].lower()


def test_provenance_integrity_missing_raw_doc_hints_add_or_remove(tmp_path: Path):
    """A lost raw/docs/ file is restored or dropped, not session-migrated (#307)."""
    vault = _prov_vault(tmp_path)
    src = vault / "wiki" / "sources" / "docs" / "gone.md"
    src.parent.mkdir(parents=True)
    src.write_text(
        "---\ntitle: Gone\ntype: source\n"
        "source_file: raw/docs/gone.md\n---\n\n## Summary\nx\n",
        encoding="utf-8",
    )
    pages = load_pages(vault / "wiki")
    issues = ProvenanceIntegrity().run(pages)
    assert len(issues) == 1
    message = issues[0]["message"]
    assert "raw/docs/gone.md" in message
    assert "llmwiki add" in message
    assert "llmwiki remove" in message
    assert "llmwiki trace" in message
    assert "migrate broken-provenance" not in message


def test_provenance_integrity_one_issue_per_broken_hop(tmp_path: Path):
    vault = _prov_vault(tmp_path)
    ent = vault / "wiki" / "entities" / "Mixed.md"
    ent.parent.mkdir(parents=True)
    ent.write_text(
        "---\ntitle: Mixed\ntype: entity\n"
        "sources: [gone-a, gone-b]\n---\n\n# Mixed\n",
        encoding="utf-8",
    )
    pages = load_pages(vault / "wiki")
    issues = ProvenanceIntegrity().run(pages)
    assert len(issues) == 2
    msgs = {i["message"] for i in issues}
    assert any("gone-a" in m for m in msgs)
    assert any("gone-b" in m for m in msgs)


def test_provenance_integrity_skips_pages_without_provenance(tmp_path: Path):
    vault = _prov_vault(tmp_path)
    bare = vault / "wiki" / "entities" / "Bare.md"
    bare.parent.mkdir(parents=True)
    bare.write_text(
        "---\ntitle: Bare\ntype: entity\n---\n\n# Bare\n",
        encoding="utf-8",
    )
    pages = load_pages(vault / "wiki")
    assert ProvenanceIntegrity().run(pages) == []


def test_provenance_integrity_noop_without_vault_path():
    """_mk_page fixtures lack a real wiki/ path — rule must stay silent."""
    pages = {
        "entities/Foo.md": _mk_page(
            {"title": "Foo", "type": "entity", "sources": ["x"]},
            "",
        ),
    }
    assert ProvenanceIntegrity().run(pages) == []
