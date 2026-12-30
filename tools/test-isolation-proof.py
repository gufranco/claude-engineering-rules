#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))

from _lib.isolation_detectors import is_test_source  # noqa: E402
from _lib.isolation_proof import (  # noqa: E402
    CONFTEST,
    NO_RANDOMLY,
    RECORD_NAME,
    SEQUENCER_SOURCE,
    Mode,
    Run,
    Runner,
    Target,
    content_hash,
    detect_runner,
    loaded_by_pytest,
    parse_node_ids,
    plan,
    updated_record,
    uses_node_runner,
    without_random_order,
)

__all__ = ["Runner", "content_hash", "default_command", "main"]

DEFAULT_COMMANDS = {
    Runner.JEST: ("pnpm", "exec", "jest"),
    Runner.VITEST: ("pnpm", "exec", "vitest", "run"),
    Runner.PYTEST: ("uv", "run", "pytest"),
    Runner.NODE: ("node", "--test"),
}
XDIST_FLAG = re.compile(r"^\s+-n\b", re.MULTILINE)
LIST_BY_NAME = ("--collect-only", "--verbosity=-1", "--rootdir=.")
ADDOPTS = "PYTEST_ADDOPTS"
COLLECT_TIMEOUT_S = 300
GIT_TIMEOUT_S = 30
TAIL_LINES = 25
NO_COVERAGE_FLAG = "--no-cov"
NODE_SHUFFLE_FLAG = "--test-randomize"
BUDGET_SPENT = "the time budget ended first; raise --budget to run it"
BUSY = "import time\nend = time.monotonic() + {limit}\nwhile time.monotonic() < end:\n    pass\n"


class ProofError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Outcome:
    mode: str
    passed: bool
    reason: str = ""
    tail: str = ""
    ran: bool = True


@dataclass(frozen=True, slots=True)
class Execution:
    passed: bool
    reason: str
    tail: str = ""
    timed_out: bool = False


def default_command(runner: Runner) -> tuple[str, ...]:
    if runner not in DEFAULT_COMMANDS:
        raise ProofError(f"--runner {runner.value} needs --command")
    return DEFAULT_COMMANDS[runner]


def _arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prove that test files pass alone, shuffled, repeated, beside their neighbours, in parallel and under load."
    )
    parser.add_argument(
        "files", nargs="+", help="Test files to prove, relative to --cwd"
    )
    parser.add_argument(
        "--cwd", default=".", help="Folder the runner starts in (default .)"
    )
    parser.add_argument(
        "--runner",
        choices=[runner.value for runner in Runner],
        help="Override runner detection",
    )
    parser.add_argument(
        "--command", help="Runner command, such as 'pnpm exec jest --testTimeout=30000'"
    )
    parser.add_argument(
        "--seeds", default="1,2,3", help="Comma-separated shuffle seeds (default 1,2,3)"
    )
    parser.add_argument(
        "--repeat", type=int, default=5, help="Runs under CPU contention (default 5)"
    )
    parser.add_argument(
        "--timeout", type=int, default=900, help="Seconds allowed per run (default 900)"
    )
    parser.add_argument(
        "--budget",
        type=int,
        default=900,
        help="Seconds allowed for all modes; modes not reached are recorded as not run (default 900)",
    )
    parser.add_argument(
        "--neighbours",
        type=int,
        default=6,
        help="Sibling test files to run beside (default 6)",
    )
    return parser.parse_args(argv)


def _git(cwd: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProofError(f"git failed: {error}") from error
    if done.returncode != 0:
        raise ProofError(f"{cwd} is not inside a git repository")
    return done.stdout.strip()


def _files(cwd: Path, names: Sequence[str]) -> tuple[str, ...]:
    paths = tuple(str(cwd / name) for name in names)
    missing = [path for path in paths if not Path(path).is_file()]
    if missing:
        raise ProofError(f"{missing[0]} does not exist")
    return paths


def _is_node_test(path: str) -> bool:
    return not path.endswith(".py") and uses_node_runner(
        Path(path).read_text(encoding="utf-8", errors="replace")
    )


def _runner(args: argparse.Namespace, cwd: Path, files: Sequence[str]) -> Runner:
    if args.runner:
        return Runner(args.runner)
    if all(_is_node_test(path) for path in files):
        return Runner.NODE
    manifest = cwd / "package.json"
    found = detect_runner(
        files, manifest.read_text(encoding="utf-8") if manifest.is_file() else None
    )
    if found is None:
        raise ProofError(
            f"cannot tell which runner runs {', '.join(files)}: pass --runner, or --runner other with --command"
        )
    return found


def _neighbours(files: Sequence[str], limit: int) -> tuple[str, ...]:
    folders = sorted({Path(path).parent for path in files})
    siblings = sorted(
        str(p)
        for folder in folders
        for p in folder.iterdir()
        if p.is_file() and is_test_source(str(p))
    )
    return tuple(path for path in siblings if path not in files)[:limit]


def _runner_environment(extra: Sequence[tuple[str, str]] = ()) -> dict[str, str]:
    inherited = dict(os.environ)
    if ADDOPTS in inherited:
        inherited = {**inherited, ADDOPTS: without_random_order(inherited[ADDOPTS])}
    return {**inherited, **dict(extra)}


def _capture(
    argv: Sequence[str], cwd: Path, timeout: int
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            list(argv),
            cwd=cwd,
            env=_runner_environment(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProofError(f"could not collect the tests: {error}") from error


def _pytest_facts(
    command: tuple[str, ...], cwd: Path, files: Sequence[str], timeout: int
) -> tuple[tuple[str, ...], bool, tuple[str, ...]]:
    timeout = max(timeout, COLLECT_TIMEOUT_S)
    collected = _capture((*command, *NO_RANDOMLY, *LIST_BY_NAME, *files), cwd, timeout)
    if collected.returncode != 0:
        raise ProofError(
            f"could not collect the tests:\n{collected.stdout}{collected.stderr}"
        )
    node_ids = parse_node_ids(collected.stdout)
    if not node_ids:
        raise ProofError(f"pytest listed no test by name:\n{collected.stdout}")
    helped = _capture((*command, "--help"), cwd, timeout)
    uncovered = (NO_COVERAGE_FLAG,) if NO_COVERAGE_FLAG in helped.stdout else ()
    return (
        node_ids,
        bool(XDIST_FLAG.search(helped.stdout)),
        uncovered,
    )


def _node_shuffles(command: tuple[str, ...], cwd: Path, timeout: int) -> bool:
    return NODE_SHUFFLE_FLAG in _capture((*command, "--help"), cwd, timeout).stdout


def _target(args: argparse.Namespace, cwd: Path, sequencer: str) -> Target:
    files = _files(cwd, args.files)
    runner = _runner(args, cwd, files)
    command = (
        tuple(shlex.split(args.command)) if args.command else default_command(runner)
    )
    neighbours = _neighbours(files, args.neighbours)
    if runner is Runner.NODE:
        neighbours = tuple(path for path in neighbours if _is_node_test(path))
    support = loaded_by_pytest(files) if runner is Runner.PYTEST else ()
    if runner is Runner.PYTEST:
        files, neighbours = (
            tuple(os.path.relpath(p, cwd) for p in files if p not in support),
            tuple(
                os.path.relpath(p, cwd) for p in neighbours if Path(p).name != CONFTEST
            ),
        )
    node_ids, parallel, extra = (
        _pytest_facts(command, cwd, files, args.timeout)
        if runner is Runner.PYTEST
        else ((), True, ())
    )
    seeds = tuple(int(seed) for seed in args.seeds.split(",") if seed.strip())
    return Target(
        runner,
        (*command, *extra),
        files,
        neighbours,
        node_ids,
        seeds,
        args.repeat,
        parallel,
        sequencer,
        runner is not Runner.NODE or _node_shuffles(command, cwd, args.timeout),
        support,
    )


@contextmanager
def _contention(active: bool, limit: int) -> Iterator[None]:
    workers = (
        [
            subprocess.Popen([sys.executable, "-c", BUSY.format(limit=limit)])
            for _ in range(os.cpu_count() or 1)
        ]
        if active
        else []
    )
    try:
        yield
    finally:
        for worker in workers:
            worker.kill()
            worker.wait(timeout=GIT_TIMEOUT_S)


def _execute(run: Run, cwd: Path, timeout: float) -> Execution:
    try:
        done = subprocess.run(
            list(run.argv),
            cwd=cwd,
            env=_runner_environment(run.env),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Execution(
            False,
            f"timed out after {timeout:.0f} s: {shlex.join(run.argv)}",
            timed_out=True,
        )
    except OSError as error:
        return Execution(False, f"could not start {run.argv[0]}: {error}")
    tail = "\n".join((done.stdout + done.stderr).splitlines()[-TAIL_LINES:])
    return Execution(
        done.returncode == 0, f"exit {done.returncode}: {shlex.join(run.argv)}", tail
    )


def _prove(mode: Mode, cwd: Path, timeout: int, deadline: float) -> Outcome:
    if mode.not_run is not None:
        return Outcome(mode.name, False, mode.not_run, ran=False)
    if mode.unsupported is not None:
        return Outcome(mode.name, False, mode.unsupported)
    with _contention(mode.contention, timeout * max(1, len(mode.runs))):
        for run in mode.runs:
            left = deadline - time.monotonic()
            done = _execute(run, cwd, min(timeout, left)) if left > 0 else None
            if done is None or (done.timed_out and left < timeout):
                return Outcome(mode.name, False, BUDGET_SPENT, ran=False)
            if not done.passed:
                return Outcome(mode.name, False, done.reason, done.tail)
    return Outcome(mode.name, True)


def _report(outcomes: Sequence[Outcome]) -> None:
    for outcome in outcomes:
        label = "FAIL" if outcome.ran else "NOT RUN"
        print(
            f"PASS {outcome.mode}"
            if outcome.passed
            else f"{label} {outcome.mode}: {outcome.reason}"
        )
        if outcome.tail:
            print("    " + outcome.tail.replace("\n", "\n    "))


def _record(cwd: Path, target: Target, not_run: Sequence[str]) -> Path:
    top = _git(cwd, "rev-parse", "--show-toplevel")
    path = cwd / _git(cwd, "rev-parse", "--git-path", RECORD_NAME)
    existing = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    digests = {
        os.path.relpath(os.path.realpath(cwd / name), top): content_hash(
            (cwd / name).read_bytes()
        )
        for name in (*target.files, *target.support)
    }
    proved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.write_text(
        json.dumps(
            updated_record(
                existing,
                digests,
                runner=target.runner.value,
                proved_at=proved_at,
                not_run=not_run,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def _run(args: argparse.Namespace) -> int:
    cwd = Path(args.cwd).absolute()
    _git(cwd, "rev-parse", "--show-toplevel")
    with tempfile.TemporaryDirectory(prefix="isolation-proof-") as scratch:
        sequencer = Path(scratch) / "sequencer.cjs"
        sequencer.write_text(SEQUENCER_SOURCE, encoding="utf-8")
        target = _target(args, cwd, str(sequencer))
        deadline = time.monotonic() + args.budget
        outcomes = [_prove(mode, cwd, args.timeout, deadline) for mode in plan(target)]
    _report(outcomes)
    if any(outcome.ran and not outcome.passed for outcome in outcomes):
        print("Not recorded: fix the failing modes, then run the proof again.")
        return 1
    if not outcomes[0].passed:
        print("Not recorded: the budget ended before the tests ran once.")
        return 1
    not_run = tuple(outcome.mode for outcome in outcomes if not outcome.ran)
    print(f"Recorded the proof in {_record(cwd, target, not_run)}")
    if not_run:
        print(f"Report these modes as not run: {', '.join(not_run)}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(sys.argv[1:] if argv is None else argv)
    try:
        return _run(args)
    except ProofError as error:
        print(f"test-isolation-proof: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
