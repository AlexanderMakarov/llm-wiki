# Functional Specification: Test runs clean up their temporary folders

- **Roadmap Item:** [#476: stop the test suite from leaving ~17,500 temp folders per run](https://github.com/AlexanderMakarov/llm-wiki/issues/476)
- **Status:** Completed
- **Author:** 4ellendger

---

## 1. Overview and Rationale (The "Why")

One full test run leaves about 17,500 folders and 713 MB in the system's temporary area, and the last three runs are kept. Where that area is on the main disk and is only cleaned at boot, contributors run out of space. A test run should clean up after itself and keep only what helps explain a failure.

Success: repeated full runs no longer use up disk space.

---

## 2. Functional Requirements (The "What")

### 2.1 A passing run leaves nothing behind

- **Acceptance Criteria:**
  - [x] Given a full test run in which every test passes, when it finishes, then none of that run's temporary folders remain. — evidence: four-part full run (7,286 tests, all green) left no run folder content; `test_passing_run_leaves_no_run_folder`.

### 2.2 A failing run keeps only useful evidence

- **Acceptance Criteria:**
  - [x] Given a run with one failing test, when it finishes, then that test's own working folder and its files are still there to inspect. — evidence: `test_failing_run_keeps_only_the_failed_tests_tmp_path`.
  - [x] Given the same run, when it finishes, then the throwaway settings and vault folders prepared for every test are gone. This includes the failing test's, because the issue asks for them to be removed after each test. — evidence: same test: all four recorded sandbox folders are gone.

### 2.3 Test results do not change

- **Acceptance Criteria:**
  - [x] Given the same code, when the full suite runs before and after this change, then the same tests pass and each test still gets its own settings and vault. — evidence: full suite green; the child tests assert that both sandbox folders exist while they run.

### 2.4 Old leftovers on the maintainer's machine are cleared

- **Acceptance Criteria:**
  - [x] Given leftovers from this project's earlier test runs on the maintainer's machine, when this work is delivered, then they are gone and temporary folders of other projects are untouched. — evidence: four old runs (about 681 MB) deleted after checking that no pytest was running; nothing else in the temp folder was touched.

---

## 3. Scope and Boundaries

### In-Scope

- The per-test settings and vault folders.
- How long test working folders are kept.
- A one-time cleanup of this project's old test leftovers on the maintainer's machine.
- Looking up a wiki page by its original file always reflects the current vault, so tests that reuse a folder name cannot see each other's data.

### Out-of-Scope

- Folders shared by a group of tests, which may remain after a failing run.
- Keeping the working folder of a test that breaks while it is still being prepared; only a test that fails while running keeps it.
- Leftovers from earlier runs on other machines.
- Any change users of the product can see.
- Other roadmap items.
