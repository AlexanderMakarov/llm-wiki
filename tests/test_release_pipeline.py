"""Tests for the PyPI release pipeline wiring (v1.1.0 · #101).

The actual PyPI upload happens on GitHub Actions, not here — these
tests keep the local-side plumbing honest so the manual PyPI setup
described in ``docs/deploy/pypi-publishing.md`` stays aligned with
what the release workflow expects.
"""

from __future__ import annotations

import os
import re

import pytest

from llmwiki import REPO_ROOT, __version__

RELEASE_YML = REPO_ROOT / ".github" / "workflows" / "release.yml"
PYPI_DOC = REPO_ROOT / "docs" / "deploy" / "pypi-publishing.md"
CHECK_SCRIPT = REPO_ROOT / "scripts" / "check-release-artifacts.sh"
PYPROJECT = REPO_ROOT / "pyproject.toml"


@pytest.fixture(scope="module")
def release_yml() -> str:
    return RELEASE_YML.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def pypi_doc() -> str:
    assert PYPI_DOC.is_file(), (
        "docs/deploy/pypi-publishing.md is missing — the release workflow "
        "references it; re-add it or update the workflow comment"
    )
    return PYPI_DOC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def pyproject() -> str:
    return PYPROJECT.read_text(encoding="utf-8")


# ─── Workflow wiring ──────────────────────────────────────────────────


def test_release_workflow_uses_oidc_trusted_publishing(release_yml: str):
    assert "id-token: write" in release_yml
    assert "pypa/gh-action-pypi-publish" in release_yml


def test_release_workflow_gated_on_pypi_publishing_variable(release_yml: str):
    # The publish job must stay gated — otherwise unconfigured repos
    # get a red CI check on every tag push.
    assert "vars.PYPI_PUBLISHING == 'true'" in release_yml


def test_release_workflow_environment_matches_docs(release_yml: str, pypi_doc: str):
    # Both sides of the trusted-publisher binding must agree on the
    # environment name. Mismatches cause PyPI to reject the OIDC token
    # with "invalid-publisher".
    assert "environment: release" in release_yml
    assert (
        "Environment name | `release`" in pypi_doc
        or "Env: release" in pypi_doc
        or "environment: release" in pypi_doc.lower()
    )


def test_release_workflow_triggers_only_on_version_tags(release_yml: str):
    # Must NOT trigger on every master push — only on vX.Y.Z tags.
    assert "tags:" in release_yml
    assert '"v*.*.*"' in release_yml or "'v*.*.*'" in release_yml


def test_release_workflow_signs_with_sigstore(release_yml: str):
    assert "sigstore/gh-action-sigstore-python" in release_yml


def test_github_release_job_runs_even_if_publish_fails(release_yml: str):
    # We commit to keeping GitHub Releases visible even when PyPI is
    # misconfigured, so the failure mode is graceful.
    assert "if: always()" in release_yml


# ─── Post-publish smoke (#210) ────────────────────────────────────────
#
# Before #210 a tag could go green having shipped nothing: the publish job
# was gated, the GitHub Release job ran `if: always()`, and no step ever
# asked PyPI whether the version was installable. These tests pin the job
# that closes that gap.


def test_release_workflow_has_a_post_publish_smoke_job(release_yml: str):
    assert re.search(r"^  smoke:$", release_yml, re.MULTILINE), (
        "release.yml lost its post-publish `smoke` job — without it a tag that "
        "publishes nothing still reports success"
    )


def test_smoke_job_runs_after_publish(release_yml: str):
    smoke = _job_block(release_yml, "smoke")
    needs = re.search(r"^    needs:\s*(.+)$", smoke, re.MULTILINE)
    assert needs is not None and "publish" in needs.group(1), (
        "`smoke` must depend on `publish` so it tests what that job uploaded"
    )


def test_smoke_job_runs_even_when_publish_was_skipped(release_yml: str):
    # `needs: publish` alone propagates a skip, which is the silent-green path
    # this job exists to close. The job must run on the build result instead.
    smoke = _job_block(release_yml, "smoke")
    assert "if: always()" in smoke, (
        "`smoke` must run with `if: always()` — otherwise a skipped `publish` "
        "skips the only check that a tag reached PyPI"
    )
    assert "needs.build.result == 'success'" in smoke
    needs = re.search(r"^    needs:\s*(.+)$", smoke, re.MULTILINE)
    assert needs is not None and "build" in needs.group(1), (
        "`smoke` reads `needs.build.result`, so `build` must be one of its "
        "`needs` — the `needs` context only carries direct dependencies"
    )


def test_smoke_job_fails_when_publish_did_not_succeed(release_yml: str):
    # Running `if: always()` is only half of it: without this precondition a
    # gate-off tag would install the *previous* release and go green.
    smoke = _job_block(release_yml, "smoke")
    assert "needs.publish.result }}\" != \"success\"" in smoke, (
        "`smoke` must hard-fail when `publish` didn't succeed — a tag that "
        "skips publish ships nothing to PyPI"
    )


def test_smoke_job_installs_the_published_distribution_from_pypi(release_yml: str):
    smoke = _job_block(release_yml, "smoke")
    # Dist name comes from pyproject at runtime (not a second hardcoded string).
    assert 'tomllib' in smoke and 'project"]["name"]' in smoke
    assert '${dist}==${version}' in smoke or '"${dist}==${version}"' in smoke, (
        "`smoke` must install <pyproject name>=='<tag>' from PyPI — installing "
        "an unpinned version or the local checkout proves nothing about the release"
    )


def test_smoke_job_asserts_the_reported_version(release_yml: str):
    smoke = _job_block(release_yml, "smoke")
    assert "llmwiki --version" in smoke, "`smoke` must check the CLI reports the tagged version"


def test_smoke_job_is_not_soft_failed(release_yml: str):
    # A `continue-on-error: true` here would restore exactly the silent-skip
    # behaviour the job exists to end.
    smoke = _job_block(release_yml, "smoke")
    # Match the YAML key, not the word — the job comments explain its absence.
    assert not re.search(r"^\s*continue-on-error\s*:", smoke, re.MULTILINE)


def _job_block(release_yml: str, job: str) -> str:
    """Return the YAML lines belonging to one top-level job."""
    lines = release_yml.splitlines()
    try:
        start = lines.index(f"  {job}:")
    except ValueError:  # pragma: no cover - guarded by the existence test
        raise AssertionError(f"release.yml has no `{job}` job") from None
    for offset, line in enumerate(lines[start + 1 :], start=start + 1):
        if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":"):
            return "\n".join(lines[start:offset])
    return "\n".join(lines[start:])


# ─── Release tag format guard (#211) ──────────────────────────────────
#
# `on.push.tags` is a glob, not a regex: `v*.*.*` still admits `v2.4.0-rc1`.
# Without a guard such a tag builds, publishes and cuts a GitHub Release, and
# only fails at the smoke job, where `pip install <dist>==2.4.0-rc1` finds
# nothing. These tests pin the fail-fast step that rejects it up front.


def _tag_guard(release_yml: str) -> re.Match[str]:
    """Return the match for the step that enforces the release tag format."""
    guard = re.search(
        r"- name: Validate the release tag\n"
        r"\s+env:\n\s+TAG: (?P<expr>\$\{\{.+\}\})\n"
        r"\s+run: \|\n(?:.*\n)*?.*\[\[ \"\$TAG\" =~ (?P<regex>\S+) \]\]",
        release_yml,
    )
    assert guard, "no step in release.yml validates the release tag format"
    return guard


def test_tag_guard_enforces_the_single_release_tag_format(release_yml: str):
    # Same regex as docker-publish.yml's guard, so both workflows accept
    # exactly the same tags. Compiled and exercised rather than compared as
    # prose: an equivalent-looking rewrite still has to reject these.
    pattern = _tag_guard(release_yml).group("regex")
    assert pattern == r"^v[0-9]+\.[0-9]+\.[0-9]+$", (
        f"the guard regex is {pattern!r}, not the single vMAJOR.MINOR.PATCH form"
    )
    accept = re.compile(pattern)
    assert accept.search("v2.4.0")
    for rejected in ("v2.4.0-rc1", "v2.4.0rc1", "2.4.0", "v2.4", "latest", "vX.Y.Z"):
        assert not accept.search(rejected), f"the guard admits {rejected!r}"


def test_tag_guard_validates_the_tag_the_run_publishes(release_yml: str):
    # This workflow is push-tag-triggered only, so there is one source for
    # the tag. Guarding some other string would leave the publish unguarded.
    assert _tag_guard(release_yml).group("expr") == "${{ github.ref_name }}", (
        "the guard must validate the same `github.ref_name` the smoke job "
        "strips the `v` from"
    )


def test_tag_guard_runs_before_anything_is_built_or_published(release_yml: str):
    # Fail-fast means the first step of the job every other job waits on —
    # a guard downstream of the build still lets a bad tag reach PyPI.
    build = _job_block(release_yml, "build")
    assert _tag_guard(release_yml).group(0) in build, (
        "the guard must live in the `build` job, which every other job needs"
    )
    assert build.index("Validate the release tag") < build.index("python -m build"), (
        "the tag is validated only after the distribution has been built"
    )
    for job in ("publish", "sign", "smoke", "github-release"):
        needs = re.search(r"^    needs:\s*(.+)$", _job_block(release_yml, job), re.MULTILINE)
        assert needs is not None and "build" in needs.group(1), (
            f"`{job}` does not wait on `build`, so the tag guard cannot gate it"
        )


# ─── Release page opening from the tag message (#457) ─────────────────


def _step(job: str, needle: str) -> str:
    """Return the one step of a job block that contains ``needle``."""
    steps = [s for s in re.split(r"^      - ", job, flags=re.MULTILINE)[1:] if needle in s]
    assert len(steps) == 1, f"expected one step with {needle!r}, found {len(steps)}"
    return steps[0]


def test_tag_summary_is_checked_before_anything_is_built(release_yml: str):
    """A tag without a summary fails `build`, the job every other job needs, before the build."""
    build = _job_block(release_yml, "build")
    step = _step(build, "release_contents.py --notes")
    assert build.index("release_contents.py --notes") < build.index("python -m build")
    assert "TAG: ${{ github.ref_name }}" in step
    assert '--notes "$TAG"' in step
    assert "continue-on-error" not in step
    # Without the tag object the check would see a lightweight tag and fail every release.
    fetch = 'git fetch --force --depth=1 origin "refs/tags/$TAG:refs/tags/$TAG"'
    assert fetch in step and step.index(fetch) < step.index("--notes")


def test_release_page_gets_the_checked_text_above_the_generated_list(release_yml: str):
    """The file `build` checked is the one the new release page opens with."""
    build = _job_block(release_yml, "build")
    written = re.search(r'--notes "\$TAG" > "\$RUNNER_TEMP/(\S+)"', build)
    assert written, "`build` does not write the opening text to a file"
    upload = _step(build, "name: release-notes")
    assert "actions/upload-artifact@" in upload
    assert f"path: ${{{{ runner.temp }}}}/{written[1]}\n" in upload

    release = _job_block(release_yml, "github-release")
    create = release[release.index("gh release create"):]
    assert f"--notes-file artifacts/release-notes/{written[1]} " in create
    assert "--generate-notes" in create


def test_release_page_text_is_not_an_asset_and_an_existing_page_keeps_its_text(release_yml: str):
    """The opening text is never attached as a file, and never overwrites an existing page."""
    release = _job_block(release_yml, "github-release")
    collected = re.search(r"for f in (.+); do", release)
    assert collected and "release-notes" not in collected[1]
    existing = release[release.index("gh release view"):release.index("gh release create")]
    assert "gh release upload" in existing
    assert "notes" not in existing


# ─── pyproject.toml must be publishable ───────────────────────────────


def test_pyproject_has_required_metadata(pyproject: str):
    # Without these fields `python -m build` + `twine check` fail and
    # PyPI rejects the sdist.
    for field in ("name =", "version =", "description =", "readme =", "requires-python =", "authors"):
        assert field in pyproject, f"pyproject.toml missing {field!r}"


def test_pyproject_version_is_major_minor_patch(pyproject: str):
    m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    assert m is not None
    v = m.group(1)
    # `vMAJOR.MINOR.PATCH` is the only release tag the workflows accept, and
    # the smoke jobs compare the packaged version against the tag minus its
    # `v`. A PEP 440 pre/post/dev spelling here is valid for PyPI but can
    # never match a tag, so it would only ever red a release.
    assert re.fullmatch(r"\d+\.\d+\.\d+", v), (
        f"pyproject.toml version {v!r} isn't MAJOR.MINOR.PATCH — it can never "
        "match a vMAJOR.MINOR.PATCH release tag."
    )


def test_pyproject_version_matches_package_version(pyproject: str):
    m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    assert m is not None
    assert m.group(1) == __version__, (
        f"pyproject.toml version {m.group(1)!r} != "
        f"llmwiki.__version__ {__version__!r} — pip install will show "
        "one value while llmwiki --version shows another"
    )


def test_pyproject_uses_package_discovery(pyproject: str):
    assert "[tool.setuptools.packages.find]" in pyproject
    assert 'include = ["llmwiki*"]' in pyproject


# ─── Doc walkthrough ──────────────────────────────────────────────────


def test_pypi_doc_mentions_trusted_publisher(pypi_doc: str):
    assert "trusted publisher" in pypi_doc.lower()
    assert "OIDC" in pypi_doc


def test_pypi_doc_mentions_publishing_variable(pypi_doc: str):
    assert "PYPI_PUBLISHING" in pypi_doc


def test_pypi_doc_names_the_packaged_distribution(pypi_doc: str, pyproject: str):
    # The walkthrough tells an operator which project to register on PyPI. If
    # it names anything but the distribution we build, the trusted-publisher
    # binding is created for a project the workflow never uploads to (#210).
    name = re.search(r'^name\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    assert name is not None
    assert f"| PyPI Project Name | `{name.group(1)}` |" in pypi_doc


def test_pypi_doc_explains_why_the_short_names_are_unavailable(pypi_doc: str):
    # Without the rationale the next maintainer retries `llm-wiki` and hits
    # PyPI's similarity rejection all over again.
    assert "llmwiki" in pypi_doc
    assert "similar" in pypi_doc.lower()


def test_pypi_doc_documents_the_smoke_job(pypi_doc: str):
    assert "smoke" in pypi_doc.lower()


def test_pypi_doc_covers_troubleshooting(pypi_doc: str):
    # Must at minimum document the three failure modes the workflow
    # can produce: skipped, invalid-publisher, 403.
    for keyword in ("publish` skipped", "invalid-publisher", "403"):
        assert keyword in pypi_doc, f"docs/deploy/pypi-publishing.md doesn't cover {keyword!r}"


# ─── Local smoke-test helper ──────────────────────────────────────────


def test_check_release_artifacts_script_exists_and_executable():
    assert CHECK_SCRIPT.is_file(), (
        "scripts/check-release-artifacts.sh is missing — it's referenced "
        "by the PyPI publishing doc as the local dry-run entry point"
    )
    assert os.access(CHECK_SCRIPT, os.X_OK), "scripts/check-release-artifacts.sh isn't executable; run `chmod +x` on it"


def test_check_release_artifacts_script_runs_twine_check():
    text = CHECK_SCRIPT.read_text(encoding="utf-8")
    # Must build AND validate — building alone doesn't catch the
    # metadata issues that trip up PyPI.
    assert "python -m build" in text or "python3 -m build" in text
    assert "twine check" in text
