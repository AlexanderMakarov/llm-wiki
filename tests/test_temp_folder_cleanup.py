"""A test run removes its temporary folders and keeps only a failed test's ``tmp_path``.

Each check runs a child pytest with the repo's real autouse fixtures and ini
settings against a private temp root, then looks at what is left on disk.
"""

# @layer: integration
# @spec: 476-test-temp-folders

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Each child test notes where its folders are, after proving they exist.
_CHILD_PRELUDE = """\
from pathlib import Path


def record(name, folder):
    assert folder.is_dir()
    with (Path(__file__).parent / name).open("a", encoding="utf-8") as log:
        log.write(f"{folder}\\n")


def use_folders(tmp_path, settings, vault):
    (tmp_path / "evidence.txt").write_text("kept for debugging", encoding="utf-8")
    record("sandboxes.log", settings.root)
    record("sandboxes.log", vault)


def test_passes(tmp_path, settings_sandbox, _isolate_default_vault):
    use_folders(tmp_path, settings_sandbox, _isolate_default_vault)
    record("passed.log", tmp_path)
"""

_CHILD_SECOND_PASS = """

def test_also_passes(tmp_path, settings_sandbox, _isolate_default_vault):
    use_folders(tmp_path, settings_sandbox, _isolate_default_vault)
    record("passed.log", tmp_path)
"""

_CHILD_FAILURE = """

def test_fails(tmp_path, settings_sandbox, _isolate_default_vault):
    use_folders(tmp_path, settings_sandbox, _isolate_default_vault)
    record("failed.log", tmp_path)
    raise AssertionError("deliberate failure")
"""


def _run_child(tmp_path: Path, body: str) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    """Run ``body`` as a test module and return the result, its folder and its temp root."""
    child = tmp_path / "child"
    temp_root = tmp_path / "temproot"
    child.mkdir()
    temp_root.mkdir()
    module = child / "test_child.py"
    module.write_text(_CHILD_PRELUDE + body, encoding="utf-8")

    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env["PYTEST_DEBUG_TEMPROOT"] = str(temp_root)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(REPO_ROOT), env.get("PYTHONPATH")]))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(REPO_ROOT / "pyproject.toml"),
            "--rootdir",
            str(child),
            "-p",
            "tests.conftest",
            "-p",
            "no:cacheprovider",
            str(module),
        ],
        cwd=child,
        env=env,
        capture_output=True,
        text=True,
    )
    return result, child, temp_root


def _recorded(log: Path) -> list[Path]:
    return [Path(line) for line in log.read_text(encoding="utf-8").splitlines()]


# @regression
def test_passing_run_leaves_no_run_folder(tmp_path: Path) -> None:
    """When every test passes, none of the run's temporary folders remain."""
    result, child, temp_root = _run_child(tmp_path, _CHILD_SECOND_PASS)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout
    used = _recorded(child / "sandboxes.log") + _recorded(child / "passed.log")
    assert all(temp_root in folder.parents for folder in used), used
    assert [p for p in temp_root.glob("*/pytest-[0-9]*") if p.is_dir()] == []


# @regression
def test_failing_run_keeps_only_the_failed_tests_tmp_path(tmp_path: Path) -> None:
    """A failed test's files stay; sandbox folders and passing tests' folders are removed."""
    result, child, temp_root = _run_child(tmp_path, _CHILD_FAILURE)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "1 failed, 1 passed" in result.stdout

    [failed] = _recorded(child / "failed.log")
    assert temp_root in failed.parents
    assert (failed / "evidence.txt").read_text(encoding="utf-8") == "kept for debugging"

    sandboxes = _recorded(child / "sandboxes.log")
    assert len(sandboxes) == 4
    assert [p for p in sandboxes + _recorded(child / "passed.log") if p.exists()] == []
    leftovers = [
        p for pattern in ("settings*", "llmwiki-default-vault*") for p in temp_root.rglob(pattern) if p.is_dir()
    ]
    assert leftovers == []
