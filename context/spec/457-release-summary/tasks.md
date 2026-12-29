# Tasks: Every release page opens with a plain summary (#457)

Spec: `context/spec/457-release-summary/` (functional + technical Approved).

- [x] **Slice 1: Preview the opening text and get a draft**
  - [x] `scripts/release_contents.py`: `--notes vX.Y.Z` from the tag message with its three failures; Draft summary block in the default output. Extend `tests/test_release_contents.py`, using real tags in a temporary git repository. **[Agent: python-development:python-pro]**
  - [x] Verify: ruff, touched tests, and `--notes` against an annotated, a lightweight and a bodyless tag in a throwaway repository. **[Agent: python-development:python-pro]**

- [x] **Slice 2: Workflows publish the text and stop without it**
  - [x] `release.yml`, `docker-publish.yml`, `pages.yml` per the technical spec; extend `tests/test_release_pipeline.py`, `tests/test_docker.py`, `tests/test_pages_deploy.py`. **[Agent: python-development:python-pro]**
  - [x] Verify: YAML parses, touched tests pass, and each new test fails when its workflow step is removed. **[Agent: python-development:python-pro]**

- [x] **Slice 3: Release instructions**
  - [x] Release skill, `RELEASE_PROCESS.md`, `.claude/commands/release.md`, `pypi-publishing.md`, `check-release-artifacts.sh`, CHANGELOG entry. **[Agent: python-development:python-pro]**
  - [x] Verify: `tests/test_209_release_skill.py` and the docs tests pass. **[Agent: python-development:python-pro]**

- [x] **Slice 4: Feature Testing & Regression**
  - [x] Check every acceptance criterion has a test or a named manual check; add missing ones to the existing test files. **[Agent: main session]**
  - [x] Run `ruff check llmwiki tests scripts` and the full `pytest`. **[Agent: main session]**
