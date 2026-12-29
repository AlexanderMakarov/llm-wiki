# Tasks: Every release page opens with a plain summary (#457)

Spec: `context/spec/457-release-summary/` (functional + technical Approved).

- [ ] **Slice 1: Preview the opening text and get a draft**
  - [ ] `scripts/release_contents.py`: `--notes vX.Y.Z` from the tag message with its three failures; Draft summary block in the default output. Extend `tests/test_release_contents.py`, using real tags in a temporary git repository. **[Agent: python-development:python-pro]**
  - [ ] Verify: ruff, touched tests, and `--notes` against an annotated, a lightweight and a bodyless tag in a throwaway repository. **[Agent: python-development:python-pro]**

- [ ] **Slice 2: Workflows publish the text and stop without it**
  - [ ] `release.yml`, `docker-publish.yml`, `pages.yml` per the technical spec; extend `tests/test_release_pipeline.py`, `tests/test_docker.py`, `tests/test_pages_deploy.py`. **[Agent: python-development:python-pro]**
  - [ ] Verify: YAML parses, touched tests pass, and each new test fails when its workflow step is removed. **[Agent: python-development:python-pro]**

- [ ] **Slice 3: Release instructions**
  - [ ] Release skill, `RELEASE_PROCESS.md`, `.claude/commands/release.md`, `pypi-publishing.md`, `check-release-artifacts.sh`, CHANGELOG entry. **[Agent: python-development:python-pro]**
  - [ ] Verify: `tests/test_209_release_skill.py` and the docs tests pass. **[Agent: python-development:python-pro]**

- [ ] **Slice 4: Feature Testing & Regression**
  - [ ] Check every acceptance criterion has a test or a named manual check; add missing ones to the existing test files. **[Agent: testing-expert]**
  - [ ] Run `ruff check llmwiki tests scripts` and the full `pytest`. **[Agent: testing-expert]**
