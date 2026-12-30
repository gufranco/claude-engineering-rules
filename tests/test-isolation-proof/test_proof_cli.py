from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from _helpers.cov_env import apply_coverage_env

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools" / "test-isolation-proof.py"
PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"
FAST = ["--seeds", "1,2,3", "--repeat", "1", "--timeout", "60"]

CLEAN = "def test_adds():\n    assert 1 + 1 == 2\n"
ORDER_DEPENDENT = (
    "SEEN = []\n\n\ndef test_first():\n    SEEN.append(1)\n    assert SEEN == [1]\n\n\n"
    "def test_second():\n    assert SEEN == [1]\n"
)
LEFTOVER = (
    "from pathlib import Path\n\nSTORE = Path(__file__).with_name('store.txt')\n\n\n"
    "def test_inserts_once():\n    assert not STORE.exists()\n    STORE.write_text('row')\n"
)
POLLUTER = (
    "import os\n\n\ndef test_sets_a_flag():\n    os.environ['ISOLATION_FLAG'] = '1'\n"
)
VICTIM = "import os\n\n\ndef test_flag_is_unset():\n    assert 'ISOLATION_FLAG' not in os.environ\n"
SLOW = "import time\n\n\ndef test_waits():\n    time.sleep(5)\n"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("test_isolation_proof_tool", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


OUTER_RUNNER_VARIABLES = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_XDIST_")


@pytest.fixture(autouse=True)
def outer_runner_settings_stay_outside(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [key for key in os.environ if key.startswith(OUTER_RUNNER_VARIABLES)]:
        monkeypatch.delenv(name)


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, timeout=30
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    (root / "tests").mkdir(parents=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Octo Cat")
    _git(root, "config", "user.email", "octocat@example.invalid")
    return root


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def _record(root: Path) -> dict[str, dict[str, str]]:
    return json.loads(
        (root / ".git" / "test-isolation-proof.json").read_text(encoding="utf-8")
    )


def test_a_clean_test_passes_every_mode_and_is_recorded(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN})

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", PYTEST, *FAST, "tests/test_math.py"]
    )

    # Assert
    digest = tool.content_hash(CLEAN.encode())
    assert (code, _record(repo)["tests/test_math.py"]["sha256"]) == (0, digest)
    assert capsys.readouterr().out.count("PASS ") == 7


def test_an_order_dependent_test_fails_the_shuffle_and_is_not_recorded(
    tool, repo, capsys
):
    # Arrange
    _write(repo, {"tests/test_order.py": ORDER_DEPENDENT})

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", PYTEST, *FAST, "tests/test_order.py"]
    )

    # Assert
    out = capsys.readouterr().out
    assert (code, "PASS alone" in out, "FAIL shuffled" in out) == (1, True, True)
    assert not (repo / ".git" / "test-isolation-proof.json").exists()


def test_a_test_that_leaves_rows_behind_fails_twice_on_one_database(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_store.py": LEFTOVER})

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", PYTEST, *FAST, "tests/test_store.py"]
    )

    # Assert
    assert (code, "FAIL twice on one database" in capsys.readouterr().out) == (1, True)


def test_a_neighbour_that_leaks_state_fails_only_when_it_runs_first(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_victim.py": VICTIM, "tests/test_polluter.py": POLLUTER})

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", PYTEST, *FAST, "tests/test_victim.py"]
    )

    # Assert
    out = capsys.readouterr().out
    assert (
        code,
        "FAIL after its neighbours" in out,
        "PASS before its neighbours" in out,
    ) == (1, True, True)


def test_a_runner_without_xdist_fails_the_parallel_mode(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN})

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--command",
            f"{PYTEST} -p no:xdist",
            *FAST,
            "tests/test_math.py",
        ]
    )

    # Assert
    out = capsys.readouterr().out
    assert (
        code,
        "FAIL parallel with its neighbours: pytest-xdist is not installed" in out,
    ) == (1, True)


def test_a_run_past_its_timeout_fails(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_slow.py": SLOW})

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--command",
            PYTEST,
            "--seeds",
            "1",
            "--repeat",
            "1",
            "--timeout",
            "1",
            "tests/test_slow.py",
        ]
    )

    # Assert
    assert (code, "timed out after 1 s" in capsys.readouterr().out) == (1, True)


def _stub_jest(root: Path) -> tuple[Path, Path]:
    log = root / "jest-calls.log"
    stub = root / "bin" / "jest"
    stub.parent.mkdir()
    stub.write_text(
        f'#!/bin/sh\nprintf "%s|%s\\n" "$*" "${{ISOLATION_ORDER:-}}" >> "{log}"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    return stub, log


def test_jest_runs_through_a_sequencer_with_the_neighbour_order(tool, repo, capsys):
    # Arrange
    stub, log = _stub_jest(repo)
    _write(
        repo,
        {
            "package.json": '{"devDependencies": {"jest": "29.7.0"}}',
            "src/a.test.ts": CLEAN,
            "src/b.test.ts": CLEAN,
        },
    )

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", str(stub), *FAST, "src/a.test.ts"]
    )

    # Assert
    calls = log.read_text(encoding="utf-8")
    assert (
        code,
        _record(repo)["src/a.test.ts"]["runner"],
        "--testSequencer=" in calls,
        f'{repo}/src/b.test.ts", "{repo}/src/a.test.ts"]' in calls,
    ) == (0, "jest", True, True)
    capsys.readouterr()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["spec/a_spec.rb"], "cannot tell which runner"),
        (["tests/missing.py"], "does not exist"),
        (
            ["--command", "definitely-not-a-runner-binary", "tests/test_math.py"],
            "could not collect",
        ),
    ],
)
def test_a_proof_that_cannot_start_exits_two(tool, repo, capsys, args, message):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN, "spec/a_spec.rb": "it { }\n"})

    # Act
    code = tool.main(["--cwd", str(repo), *args])

    # Assert
    assert (code, message in capsys.readouterr().err) == (2, True)


def test_a_folder_outside_git_exits_two(tool, tmp_path, capsys):
    # Arrange
    _write(tmp_path, {"tests/test_math.py": CLEAN})

    # Act
    code = tool.main(
        ["--cwd", str(tmp_path), "--command", PYTEST, "tests/test_math.py"]
    )

    # Assert
    assert (code, "not inside a git repository" in capsys.readouterr().err) == (2, True)


@pytest.mark.parametrize(
    ("runner", "expected"),
    [
        ("jest", ("pnpm", "exec", "jest")),
        ("vitest", ("pnpm", "exec", "vitest", "run")),
        ("pytest", ("uv", "run", "pytest")),
    ],
)
def test_each_runner_has_a_default_command(tool, runner, expected):
    # Arrange
    chosen = tool.Runner(runner)

    # Act
    command = tool.default_command(chosen)

    # Assert
    assert command == expected


def test_a_runner_override_skips_detection(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN})

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--runner",
            "pytest",
            "--command",
            PYTEST,
            *FAST,
            "tests/test_math.py",
        ]
    )

    # Assert
    assert (code, "Recorded the proof in" in capsys.readouterr().out) == (0, True)


def test_a_file_that_does_not_collect_exits_two(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_broken.py": "def test_broken(:\n    pass\n"})

    # Act
    code = tool.main(["--cwd", str(repo), "--command", PYTEST, "tests/test_broken.py"])

    # Assert
    assert (code, "could not collect the tests:" in capsys.readouterr().err) == (
        2,
        True,
    )


def test_a_runner_binary_that_cannot_start_fails_every_mode(tool, repo, capsys):
    # Arrange
    _write(repo, {"src/a.test.ts": CLEAN})

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--runner",
            "jest",
            "--command",
            "definitely-not-a-runner-binary",
            *FAST,
            "src/a.test.ts",
        ]
    )

    # Assert
    out = capsys.readouterr().out
    assert (code, out.count("could not start definitely-not-a-runner-binary")) == (1, 7)


def test_git_missing_from_path_exits_two(tool, repo, capsys, monkeypatch, tmp_path):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN})
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    # Act
    code = tool.main(["--cwd", str(repo), "--command", PYTEST, "tests/test_math.py"])

    # Assert
    assert (code, "git failed:" in capsys.readouterr().err) == (2, True)


def test_the_script_runs_as_a_command():
    # Arrange
    env = apply_coverage_env(dict(os.environ))

    # Act
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )

    # Assert
    assert (done.returncode, "Prove that test files pass alone" in done.stdout) == (
        0,
        True,
    )


def test_random_order_options_in_pytest_addopts_do_not_break_the_proof(
    tool, repo, capsys, monkeypatch
):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN})
    monkeypatch.setenv("PYTEST_ADDOPTS", "--randomly-seed=11 -p no:cacheprovider")

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", PYTEST, *FAST, "tests/test_math.py"]
    )

    # Assert
    assert (code, capsys.readouterr().out.count("PASS ")) == (0, 7)


SLOW_IMPORT = (
    "import time\n\ntime.sleep(2)\n\n\ndef test_imports():\n    assert 1 + 1 == 2\n"
)


def test_collection_is_not_bound_by_the_per_run_timeout(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_slow_import.py": SLOW_IMPORT})

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--command",
            PYTEST,
            "--seeds",
            "1",
            "--repeat",
            "1",
            "--timeout",
            "1",
            "tests/test_slow_import.py",
        ]
    )

    # Assert
    assert (code, "timed out after 1 s" in capsys.readouterr().out) == (1, True)


NODE_TEST = "import test from 'node:test'\ntest('adds', () => {})\n"


def _stub(root: Path, name: str, body: str) -> Path:
    stub = root / "bin" / name
    stub.parent.mkdir(exist_ok=True)
    stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    stub.chmod(0o755)
    return stub


def test_a_node_test_is_detected_beside_node_neighbours_only(tool, repo, capsys):
    # Arrange
    _write(
        repo,
        {
            "ci/plan.test.mjs": NODE_TEST,
            "ci/other.test.mjs": NODE_TEST,
            "ci/jest.test.js": "it('x', () => {})\n",
        },
    )
    log = repo / "calls.log"
    stub = _stub(repo, "node", f'echo "$*" >> "{log}"\necho " --test-randomize"')

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", f"{stub} --test", *FAST, "ci/plan.test.mjs"]
    )

    # Assert
    calls = log.read_text(encoding="utf-8")
    entry = _record(repo)["ci/plan.test.mjs"]
    assert (code, entry["runner"], "notRun" in entry) == (0, "node", False)
    assert ("other.test.mjs" in calls, "jest.test.js" in calls) == (True, False)
    capsys.readouterr()


def test_an_undetected_runner_is_proved_through_its_command(tool, repo, capsys):
    # Arrange
    _write(repo, {"spec/a_spec.rb": "it { }\n"})
    stub = _stub(repo, "rspec", "exit 0")

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--runner",
            "other",
            "--command",
            str(stub),
            *FAST,
            "spec/a_spec.rb",
        ]
    )

    # Assert
    out = capsys.readouterr().out
    assert (code, _record(repo)["spec/a_spec.rb"]["notRun"]) == (0, ["shuffled"])
    assert "Report these modes as not run: shuffled" in out


def test_an_unknown_runner_without_a_command_exits_two(tool, repo, capsys):
    # Arrange
    _write(repo, {"spec/a_spec.rb": "it { }\n"})

    # Act
    code = tool.main(["--cwd", str(repo), "--runner", "other", "spec/a_spec.rb"])

    # Assert
    assert (code, "needs --command" in capsys.readouterr().err) == (2, True)


def test_modes_past_the_budget_are_recorded_as_not_run(tool, repo, capsys):
    # Arrange
    _write(repo, {"spec/a_spec.rb": "it { }\n"})
    marker = repo / "ran-once"
    stub = _stub(repo, "rspec", f'[ -e "{marker}" ] && exec sleep 30\ntouch "{marker}"')

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--runner",
            "other",
            "--command",
            str(stub),
            "--budget",
            "3",
            "spec/a_spec.rb",
        ]
    )

    # Assert
    out = capsys.readouterr().out
    assert (code, "PASS alone" in out, "FAIL" in out) == (0, True, False)
    assert _record(repo)["spec/a_spec.rb"]["notRun"] == [
        "shuffled",
        "twice on one database",
        "beside its neighbours",
        "under CPU contention",
    ]


def test_a_budget_that_ends_before_the_first_run_records_nothing(tool, repo, capsys):
    # Arrange
    _write(repo, {"spec/a_spec.rb": "it { }\n"})
    stub = _stub(repo, "rspec", "exit 0")

    # Act
    code = tool.main(
        [
            "--cwd",
            str(repo),
            "--runner",
            "other",
            "--command",
            str(stub),
            "--budget",
            "0",
            "spec/a_spec.rb",
        ]
    )

    # Assert
    assert (code, "before the tests ran once" in capsys.readouterr().out) == (1, True)
    assert not (repo / ".git" / "test-isolation-proof.json").exists()


def test_two_changed_conftests_are_proved_through_the_tests_below_them(
    tool, repo, capsys
):
    # Arrange
    files = {
        "tests/conftest.py": "",
        "tests/test_a.py": "def test_a():\n    pass\n",
        "tests/deep/conftest.py": "",
        "tests/deep/test_b.py": "def test_b():\n    pass\n",
    }
    _write(repo, files)

    # Act
    code = tool.main(["--cwd", str(repo), "--command", PYTEST, *FAST, *files])

    # Assert
    assert (code, set(_record(repo))) == (0, set(files)), capsys.readouterr()


def test_a_sibling_conftest_and_a_coverage_gate_do_not_fail_the_proof(
    tool, repo, capsys
):
    # Arrange
    passing = "def test_ok():\n    pass\n"
    _write(
        repo,
        {
            "pyproject.toml": (
                "[tool.pytest.ini_options]\n"
                'addopts = "--cov=app --cov-fail-under=100"\n'
            ),
            "app/__init__.py": "VALUE = 1\n",
            "tests/a/conftest.py": "",
            "tests/a/test_a.py": passing,
            "tests/b/conftest.py": "",
            "tests/b/test_b.py": passing,
        },
    )
    files = ("tests/a/test_a.py", "tests/b/test_b.py")

    # Act
    code = tool.main(["--cwd", str(repo), "--command", PYTEST, *FAST, *files])

    # Assert
    assert (code, set(_record(repo))) == (0, set(files)), capsys.readouterr()


QUIET_PACKAGE = '[tool.pytest.ini_options]\ntestpaths = ["tests"]\naddopts = "-q"\n'


def test_a_quiet_package_below_the_start_folder_still_shuffles_each_test(
    tool, repo, capsys
):
    # Arrange
    _write(
        repo,
        {
            "tools/pyproject.toml": QUIET_PACKAGE,
            "tools/tests/test_order.py": ORDER_DEPENDENT,
        },
    )

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", PYTEST, *FAST, "tools/tests/test_order.py"]
    )

    # Assert
    out = capsys.readouterr().out
    assert (code, "PASS alone" in out, "FAIL shuffled: exit 1" in out) == (
        1,
        True,
        True,
    )


def test_a_helper_in_a_quiet_package_is_proved_beside_the_test_that_loads_it(
    tool, repo, capsys
):
    # Arrange
    files = {
        "tools/tests/numbers_help.py": "def doubled(value):\n    return value * 2\n",
        "tools/tests/test_double.py": (
            "from numbers_help import doubled\n\n\n"
            "def test_doubles():\n    assert doubled(2) == 4\n"
        ),
    }
    _write(repo, {"tools/pyproject.toml": QUIET_PACKAGE, **files})

    # Act
    code = tool.main(["--cwd", str(repo), "--command", PYTEST, *FAST, *files])

    # Assert
    assert (code, set(_record(repo))) == (0, set(files)), capsys.readouterr()


def test_a_collection_that_names_no_test_proves_nothing(tool, repo, capsys):
    # Arrange
    _write(repo, {"tests/test_math.py": CLEAN})
    stub = _stub(repo, "pytest", 'echo "tests/test_math.py: 1"')

    # Act
    code = tool.main(
        ["--cwd", str(repo), "--command", str(stub), *FAST, "tests/test_math.py"]
    )

    # Assert
    assert (code, "listed no test by name" in capsys.readouterr().err) == (2, True)
    assert not (repo / ".git" / "test-isolation-proof.json").exists()
