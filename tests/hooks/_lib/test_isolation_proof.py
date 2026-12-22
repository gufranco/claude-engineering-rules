from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.isolation_proof import (  # noqa: E402
    Runner,
    Target,
    content_hash,
    detect_runner,
    missing_proofs,
    parse_node_ids,
    plan,
    updated_record,
    without_random_order,
)

FILES = ("/repo/src/a.test.ts",)
NEIGHBOURS = ("/repo/src/b.test.ts", "/repo/src/c.test.ts")


def _target(runner: Runner, **overrides: object) -> Target:
    base: dict[str, object] = {
        "runner": runner,
        "command": ("tool",),
        "files": FILES,
        "neighbours": NEIGHBOURS,
        "node_ids": (),
        "seeds": (11, 22),
        "repeat": 2,
        "parallel_available": True,
        "sequencer": "/tmp/sequencer.cjs",
    }
    return Target(**{**base, **overrides})  # type: ignore[arg-type]


def _shape(target: Target) -> list[tuple[str, int, bool, str | None]]:
    return [(m.name, len(m.runs), m.contention, m.unsupported) for m in plan(target)]


def test_jest_plan_covers_every_mode() -> None:
    # Arrange
    target = _target(Runner.JEST)

    # Act
    shape = _shape(target)

    # Assert
    assert shape == [
        ("alone", 1, False, None),
        ("shuffled", 2, False, None),
        ("twice on one database", 2, False, None),
        ("after its neighbours", 1, False, None),
        ("before its neighbours", 1, False, None),
        ("parallel with its neighbours", 1, False, None),
        ("under CPU contention", 2, True, None),
    ]


def test_jest_neighbour_order_rides_a_custom_sequencer() -> None:
    # Arrange
    target = _target(Runner.JEST)

    # Act
    after = next(m for m in plan(target) if m.name == "after its neighbours").runs[0]

    # Assert
    assert (after.argv, after.env) == (
        (
            "tool",
            "--runInBand",
            "--testSequencer=/tmp/sequencer.cjs",
            "--runTestsByPath",
            *NEIGHBOURS,
            *FILES,
        ),
        (
            (
                "ISOLATION_ORDER",
                '["/repo/src/b.test.ts", "/repo/src/c.test.ts", "/repo/src/a.test.ts"]',
            ),
        ),
    )


def test_jest_shuffle_passes_each_seed() -> None:
    # Arrange
    target = _target(Runner.JEST)

    # Act
    runs = next(m for m in plan(target) if m.name == "shuffled").runs

    # Assert
    assert [run.argv for run in runs] == [
        ("tool", "--runInBand", "--randomize", "--seed=11", "--runTestsByPath", *FILES),
        ("tool", "--runInBand", "--randomize", "--seed=22", "--runTestsByPath", *FILES),
    ]


def test_vitest_shuffles_files_and_tests_together() -> None:
    # Arrange
    target = _target(Runner.VITEST)

    # Act
    modes = {m.name: [run.argv for run in m.runs] for m in plan(target)}

    # Assert
    assert modes["beside its neighbours, shuffled"] == [
        (
            "tool",
            "--no-file-parallelism",
            "--sequence.shuffle",
            "--sequence.seed=11",
            *NEIGHBOURS,
            *FILES,
        ),
        (
            "tool",
            "--no-file-parallelism",
            "--sequence.shuffle",
            "--sequence.seed=22",
            *NEIGHBOURS,
            *FILES,
        ),
    ]


def test_pytest_plan_shuffles_node_ids_and_repeats_in_one_process() -> None:
    # Arrange
    ids = (
        "tests/test_a.py::test_one",
        "tests/test_a.py::test_two",
        "tests/test_a.py::test_three",
    )
    target = _target(
        Runner.PYTEST,
        files=("tests/test_a.py",),
        neighbours=("tests/test_b.py",),
        node_ids=ids,
    )

    # Act
    modes = {m.name: m for m in plan(target)}

    # Assert
    assert (
        sorted(modes["shuffled"].runs[0].argv[3:]) == sorted(ids),
        modes["twice on one database"].runs[0].argv,
        modes["parallel with its neighbours"].runs[0].argv,
    ) == (
        True,
        (
            "tool",
            "-p",
            "no:randomly",
            "--keep-duplicates",
            "tests/test_a.py",
            "tests/test_a.py",
        ),
        ("tool", "-p", "no:randomly", "-n", "4", "tests/test_a.py", "tests/test_b.py"),
    )


def test_pytest_without_xdist_reports_the_parallel_mode_unsupported() -> None:
    # Arrange
    target = _target(
        Runner.PYTEST,
        files=("tests/test_a.py",),
        neighbours=(),
        parallel_available=False,
    )

    # Act
    parallel = next(m for m in plan(target) if m.name == "parallel with its neighbours")

    # Assert
    assert (parallel.runs, parallel.unsupported) == (
        (),
        "pytest-xdist is not installed, so the parallel mode cannot run",
    )


@pytest.mark.parametrize(
    ("files", "manifest", "expected"),
    [
        (("tests/test_a.py",), None, Runner.PYTEST),
        (("src/a.test.ts",), '{"devDependencies": {"vitest": "3.0.0"}}', Runner.VITEST),
        (("src/a.test.ts",), '{"devDependencies": {"jest": "29.7.0"}}', Runner.JEST),
        (("src/a.test.ts",), '{"scripts": {"test": "jest --forceExit"}}', Runner.JEST),
        (("src/a.test.ts",), "{}", None),
        (("src/a.test.ts",), "{not json", None),
        (("src/a.test.ts",), None, None),
        (("tests/test_a.py", "src/a.test.ts"), "{}", None),
    ],
)
def test_detect_runner_reads_the_suffix_and_the_manifest(
    files: tuple[str, ...], manifest: str | None, expected: Runner | None
) -> None:
    # Arrange
    candidates = files

    # Act
    runner = detect_runner(candidates, manifest)

    # Assert
    assert runner is expected


def test_parse_node_ids_keeps_only_collected_items() -> None:
    # Arrange
    output = "tests/test_a.py::test_one\ntests/test_a.py::TestX::test_two\n\n2 tests collected in 0.01s\n"

    # Act
    ids = parse_node_ids(output)

    # Assert
    assert ids == ("tests/test_a.py::test_one", "tests/test_a.py::TestX::test_two")


def test_a_record_proves_only_the_exact_content_it_was_taken_on() -> None:
    # Arrange
    proved = updated_record(
        {},
        {"src/a.test.ts": content_hash(b"one")},
        runner="jest",
        proved_at="2026-12-15T20:00:00Z",
    )
    current = {
        "src/a.test.ts": content_hash(b"two"),
        "src/b.test.ts": content_hash(b"three"),
    }

    # Act
    missing = missing_proofs(proved, current)

    # Assert
    assert missing == ("src/a.test.ts", "src/b.test.ts")


def test_a_matching_record_leaves_nothing_missing() -> None:
    # Arrange
    digest = content_hash(b"same")
    proved = updated_record(
        {"old.test.ts": {"sha256": "x"}},
        {"src/a.test.ts": digest},
        runner="pytest",
        proved_at="t",
    )

    # Act
    missing = missing_proofs(proved, {"src/a.test.ts": digest})

    # Assert
    assert (missing, sorted(proved)) == ((), ["old.test.ts", "src/a.test.ts"])


def test_pytest_shuffle_always_tries_the_reverse_order_first() -> None:
    # Arrange
    ids = ("tests/test_a.py::test_one", "tests/test_a.py::test_two")
    target = _target(
        Runner.PYTEST, files=("tests/test_a.py",), neighbours=(), node_ids=ids
    )

    # Act
    runs = next(m for m in plan(target) if m.name == "shuffled").runs

    # Assert
    assert (runs[0].argv[3:], len(runs)) == (tuple(reversed(ids)), 3)


@pytest.mark.parametrize(
    ("addopts", "expected"),
    [
        ("--randomly-seed=11 --no-cov", "--no-cov"),
        ("--randomly-seed 11 -p randomly --tb=short", "--tb=short"),
        ("-p no:randomly --randomly-dont-reset-seed -x", "-x"),
        ("-q --maxfail=2", "-q --maxfail=2"),
        ("", ""),
    ],
)
def test_random_order_options_leave_pytest_addopts(addopts: str, expected: str) -> None:
    # Arrange
    options = addopts

    # Act
    kept = without_random_order(options)

    # Assert
    assert kept == expected


def test_pytest_alone_skips_a_support_file_that_collects_no_tests() -> None:
    # Arrange
    target = _target(
        Runner.PYTEST,
        files=("tests/conftest.py", "tests/test_a.py"),
        node_ids=("tests/test_a.py::test_one",),
    )

    # Act
    modes = {m.name: m for m in plan(target)}

    # Assert
    assert [run.argv for run in modes["alone"].runs] == [
        ("tool", "-p", "no:randomly", "tests/test_a.py")
    ]
    assert modes["twice on one database"].runs[0].argv[-2:] == (
        "tests/conftest.py",
        "tests/test_a.py",
    )


def test_pytest_alone_keeps_every_file_when_none_collects_tests() -> None:
    # Arrange
    target = _target(Runner.PYTEST, files=("tests/conftest.py",), node_ids=())

    # Act
    modes = {m.name: m for m in plan(target)}

    # Assert
    assert [run.argv for run in modes["alone"].runs] == [
        ("tool", "-p", "no:randomly", "tests/conftest.py")
    ]


def test_node_plan_covers_every_mode() -> None:
    # Arrange
    target = _target(Runner.NODE)

    # Act
    modes = {m.name: [run.argv for run in m.runs] for m in plan(target)}

    # Assert
    assert modes == {
        "alone": [("tool", *FILES)],
        "shuffled": [
            ("tool", "--test-randomize", "--test-random-seed=11", *FILES),
            ("tool", "--test-randomize", "--test-random-seed=22", *FILES),
        ],
        "in one process with its neighbours, shuffled": [
            (
                "tool",
                "--test-randomize",
                f"--test-random-seed={seed}",
                "--test-isolation=none",
                *NEIGHBOURS,
                *FILES,
            )
            for seed in (11, 22)
        ],
        "twice on one database": [("tool", *FILES), ("tool", *FILES)],
        "parallel with its neighbours": [
            ("tool", "--test-concurrency=4", *FILES, *NEIGHBOURS)
        ],
        "under CPU contention": [("tool", *FILES), ("tool", *FILES)],
    }


def test_node_without_a_shuffle_flag_marks_both_shuffles_not_run() -> None:
    # Arrange
    target = _target(Runner.NODE, shuffle_available=False)

    # Act
    skipped = [(m.name, m.not_run) for m in plan(target) if m.not_run]

    # Assert
    reason = "this Node.js has no --test-randomize"
    assert skipped == [
        ("shuffled", reason),
        ("in one process with its neighbours, shuffled", reason),
    ]


def test_an_unknown_runner_runs_every_mode_but_the_shuffle() -> None:
    # Arrange
    target = _target(Runner.OTHER)

    # Act
    modes = [(m.name, len(m.runs), m.not_run) for m in plan(target)]

    # Assert
    assert modes == [
        ("alone", 1, None),
        ("shuffled", 0, "the runner has no shuffle option this tool knows"),
        ("twice on one database", 2, None),
        ("beside its neighbours", 1, None),
        ("under CPU contention", 2, None),
    ]


def test_the_record_names_the_modes_that_did_not_run() -> None:
    # Arrange
    digests = {"a.test.mjs": "d1"}

    # Act
    record = updated_record(
        {},
        digests,
        runner="node",
        proved_at="2026-01-01T00:00:00Z",
        not_run=("shuffled",),
    )

    # Assert
    assert record == {
        "a.test.mjs": {
            "sha256": "d1",
            "runner": "node",
            "provedAt": "2026-01-01T00:00:00Z",
            "notRun": ["shuffled"],
        }
    }
