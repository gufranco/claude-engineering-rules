from __future__ import annotations

import hashlib
import json
import random
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePath

PARALLEL_WORKERS = "4"
NO_RANDOMLY = ("-p", "no:randomly")
ORDER_ENV = "ISOLATION_ORDER"
RECORD_NAME = "test-isolation-proof.json"
SEQUENCER_SOURCE = (
    "const { createRequire } = require('node:module');\n"
    "const local = createRequire(process.cwd() + '/package.json');\n"
    "const Base = local('@jest/test-sequencer').default;\n"
    "const order = JSON.parse(process.env.ISOLATION_ORDER || '[]');\n"
    "const rank = (test) => { const at = order.indexOf(test.path); return at < 0 ? order.length : at; };\n"
    "module.exports = class extends Base {\n"
    "  sort(tests) { return [...tests].sort((a, b) => rank(a) - rank(b)); }\n"
    "};\n"
)
NO_XDIST = "pytest-xdist is not installed, so the parallel mode cannot run"
CONFTEST = "conftest.py"
NO_NODE_SHUFFLE = "this Node.js has no --test-randomize"
NO_KNOWN_SHUFFLE = "the runner has no shuffle option this tool knows"
NODE_TEST_IMPORT = re.compile(r"[\"']node:test[\"']")
JS_TEST_CALL = re.compile(r"(?<![\w.$])(?:it|test|describe|suite)\s*[.(]")


class Runner(str, Enum):
    JEST = "jest"
    VITEST = "vitest"
    PYTEST = "pytest"
    NODE = "node"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Run:
    argv: tuple[str, ...]
    env: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Mode:
    name: str
    runs: tuple[Run, ...]
    contention: bool = False
    unsupported: str | None = None
    not_run: str | None = None


@dataclass(frozen=True, slots=True)
class Target:
    runner: Runner
    command: tuple[str, ...]
    files: tuple[str, ...]
    neighbours: tuple[str, ...]
    node_ids: tuple[str, ...]
    seeds: tuple[int, ...]
    repeat: int
    parallel_available: bool
    sequencer: str
    shuffle_available: bool = True
    support: tuple[str, ...] = ()


def _jest_ordered(target: Target, name: str, order: tuple[str, ...]) -> Mode:
    argv = (
        *target.command,
        "--runInBand",
        f"--testSequencer={target.sequencer}",
        "--runTestsByPath",
        *order,
    )
    return Mode(name, (Run(argv, ((ORDER_ENV, json.dumps(list(order))),)),))


def _jest_plan(target: Target) -> tuple[Mode, ...]:
    serial = (*target.command, "--runInBand", "--runTestsByPath")
    together = Run((*serial, *target.files))
    return (
        Mode("alone", tuple(Run((*serial, path)) for path in target.files)),
        Mode(
            "shuffled",
            tuple(
                Run(
                    (
                        *target.command,
                        "--runInBand",
                        "--randomize",
                        f"--seed={seed}",
                        "--runTestsByPath",
                        *target.files,
                    )
                )
                for seed in target.seeds
            ),
        ),
        Mode("twice on one database", (together, together)),
        _jest_ordered(
            target, "after its neighbours", (*target.neighbours, *target.files)
        ),
        _jest_ordered(
            target, "before its neighbours", (*target.files, *target.neighbours)
        ),
        Mode(
            "parallel with its neighbours",
            (
                Run(
                    (
                        *target.command,
                        f"--maxWorkers={PARALLEL_WORKERS}",
                        "--runTestsByPath",
                        *target.files,
                        *target.neighbours,
                    )
                ),
            ),
        ),
        Mode("under CPU contention", (together,) * target.repeat, contention=True),
    )


def _vitest_plan(target: Target) -> tuple[Mode, ...]:
    together = Run((*target.command, *target.files))
    beside = (*target.neighbours, *target.files)
    return (
        Mode("alone", tuple(Run((*target.command, path)) for path in target.files)),
        Mode(
            "shuffled",
            tuple(
                Run(
                    (
                        *target.command,
                        "--sequence.shuffle",
                        f"--sequence.seed={seed}",
                        *target.files,
                    )
                )
                for seed in target.seeds
            ),
        ),
        Mode("twice on one database", (together, together)),
        Mode(
            "beside its neighbours, shuffled",
            tuple(
                Run(
                    (
                        *target.command,
                        "--no-file-parallelism",
                        "--sequence.shuffle",
                        f"--sequence.seed={seed}",
                        *beside,
                    )
                )
                for seed in target.seeds
            ),
        ),
        Mode(
            "parallel with its neighbours",
            (Run((*target.command, *target.files, *target.neighbours)),),
        ),
        Mode("under CPU contention", (together,) * target.repeat, contention=True),
    )


def _shuffled(items: Sequence[str], seed: int) -> tuple[str, ...]:
    return tuple(random.Random(seed).sample(list(items), len(items)))


def _pytest_parallel(target: Target, base: tuple[str, ...]) -> Mode:
    name = "parallel with its neighbours"
    if not target.parallel_available:
        return Mode(name, (), unsupported=NO_XDIST)
    return Mode(
        name, (Run((*base, "-n", PARALLEL_WORKERS, *target.files, *target.neighbours)),)
    )


def _holding_tests(target: Target) -> tuple[str, ...]:
    holders = tuple(
        path
        for path in target.files
        if any(node.startswith(f"{path}::") for node in target.node_ids)
    )
    return holders or target.files


def _pytest_plan(target: Target) -> tuple[Mode, ...]:
    base = (*target.command, *NO_RANDOMLY)
    items = target.node_ids or target.files
    together = Run((*base, *target.files))
    return (
        Mode("alone", tuple(Run((*base, path)) for path in _holding_tests(target))),
        Mode(
            "shuffled",
            (
                Run((*base, *reversed(items))),
                *(Run((*base, *_shuffled(items, seed))) for seed in target.seeds),
            ),
        ),
        Mode(
            "twice on one database",
            (Run((*base, "--keep-duplicates", *target.files, *target.files)),),
        ),
        Mode(
            "after its neighbours", (Run((*base, *target.neighbours, *target.files)),)
        ),
        Mode(
            "before its neighbours", (Run((*base, *target.files, *target.neighbours)),)
        ),
        _pytest_parallel(target, base),
        Mode("under CPU contention", (together,) * target.repeat, contention=True),
    )


def _node_shuffled(target: Target) -> tuple[Mode, ...]:
    names = ("shuffled", "in one process with its neighbours, shuffled")
    if not target.shuffle_available:
        return tuple(Mode(name, (), not_run=NO_NODE_SHUFFLE) for name in names)
    seeded = [
        (*target.command, "--test-randomize", f"--test-random-seed={seed}")
        for seed in target.seeds
    ]
    beside = (*target.neighbours, *target.files)
    return (
        Mode(names[0], tuple(Run((*argv, *target.files)) for argv in seeded)),
        Mode(
            names[1],
            tuple(Run((*argv, "--test-isolation=none", *beside)) for argv in seeded),
        ),
    )


def _node_plan(target: Target) -> tuple[Mode, ...]:
    together = Run((*target.command, *target.files))
    beside = Run(
        (
            *target.command,
            f"--test-concurrency={PARALLEL_WORKERS}",
            *target.files,
            *target.neighbours,
        )
    )
    return (
        Mode("alone", tuple(Run((*target.command, path)) for path in target.files)),
        *_node_shuffled(target),
        Mode("twice on one database", (together, together)),
        Mode("parallel with its neighbours", (beside,)),
        Mode("under CPU contention", (together,) * target.repeat, contention=True),
    )


def _other_plan(target: Target) -> tuple[Mode, ...]:
    together = Run((*target.command, *target.files))
    return (
        Mode("alone", tuple(Run((*target.command, path)) for path in target.files)),
        Mode("shuffled", (), not_run=NO_KNOWN_SHUFFLE),
        Mode("twice on one database", (together, together)),
        Mode(
            "beside its neighbours",
            (Run((*target.command, *target.neighbours, *target.files)),),
        ),
        Mode("under CPU contention", (together,) * target.repeat, contention=True),
    )


PLANS: Mapping[Runner, Callable[[Target], tuple[Mode, ...]]] = {
    Runner.JEST: _jest_plan,
    Runner.VITEST: _vitest_plan,
    Runner.PYTEST: _pytest_plan,
    Runner.NODE: _node_plan,
    Runner.OTHER: _other_plan,
}


def plan(target: Target) -> tuple[Mode, ...]:
    return PLANS[target.runner](target)


def _manifest_runner(manifest: str) -> Runner | None:
    try:
        data = json.loads(manifest)
    except ValueError:
        return None
    packages = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
    script = str(data.get("scripts", {}).get("test", ""))
    for runner in (Runner.VITEST, Runner.JEST):
        if runner.value in packages or runner.value in script.split():
            return runner
    return None


def detect_runner(files: Sequence[str], manifest: str | None) -> Runner | None:
    python = [path.endswith(".py") for path in files]
    if all(python):
        return Runner.PYTEST
    if any(python) or manifest is None:
        return None
    return _manifest_runner(manifest)


def parse_node_ids(output: str) -> tuple[str, ...]:
    return tuple(line.strip() for line in output.splitlines() if "::" in line)


def loaded_by_pytest(files: Sequence[str]) -> tuple[str, ...]:
    tests = [PurePath(path) for path in files if PurePath(path).name != CONFTEST]
    return tuple(
        path
        for path in files
        if PurePath(path).name == CONFTEST
        and any(PurePath(path).parent in test.parents for test in tests)
    )


def uses_node_runner(source: str) -> bool:
    return NODE_TEST_IMPORT.search(source) is not None


def needs_proof(name: str, data: bytes) -> bool:
    if name.endswith(".py"):
        return True
    return JS_TEST_CALL.search(data.decode("utf-8", "replace")) is not None


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def updated_record(
    existing: Mapping[str, object],
    digests: Mapping[str, str],
    *,
    runner: str,
    proved_at: str,
    not_run: Sequence[str] = (),
) -> dict[str, object]:
    unproven = {"notRun": list(not_run)} if not_run else {}
    fresh = {
        path: {"sha256": digest, "runner": runner, "provedAt": proved_at, **unproven}
        for path, digest in digests.items()
    }
    return {**existing, **fresh}


def _proves(entry: object, digest: str) -> bool:
    return isinstance(entry, dict) and entry.get("sha256") == digest


def missing_proofs(
    record: Mapping[str, object], current: Mapping[str, str]
) -> tuple[str, ...]:
    return tuple(
        sorted(
            path
            for path, digest in current.items()
            if not _proves(record.get(path), digest)
        )
    )


RANDOM_ORDER_PLUGINS = frozenset({"randomly", "no:randomly"})
RANDOM_ORDER_PREFIX = "--randomly-"
RANDOM_SEED_FLAG = "--randomly-seed"


def _random_order_word(words: Sequence[str], index: int) -> bool:
    word = words[index]
    previous = words[index - 1] if index else ""
    following = words[index + 1] if index + 1 < len(words) else ""
    return (
        word.startswith(RANDOM_ORDER_PREFIX)
        or (word == "-p" and following in RANDOM_ORDER_PLUGINS)
        or (previous == "-p" and word in RANDOM_ORDER_PLUGINS)
        or previous == RANDOM_SEED_FLAG
    )


def without_random_order(addopts: str) -> str:
    words = shlex.split(addopts)
    return shlex.join(
        word for index, word in enumerate(words) if not _random_order_word(words, index)
    )
