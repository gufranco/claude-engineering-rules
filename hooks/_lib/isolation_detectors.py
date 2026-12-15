from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from pathlib import Path, PurePosixPath

from .guard_runner import Edit, Finding
from .polyglot_mutation_common import CommentStyle, mask_source
from .isolation_python import PY_DETECTORS
from .isolation_text import (
    BUDGET,
    FLUSH,
    RANDOM,
    READ,
    RECEIVER_WINDOW,
    RETRY,
    WAIT_FIX,
    WRITE_FIX,
    Detector,
    Hit,
    Source,
    arguments,
    chain_after,
    close_paren,
    last_argument,
    pattern_hits,
    positive,
    seeded_identities,
    sql_whole_table,
)
from .test_paths import is_test_file

JS_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"})
PY_SUFFIX = ".py"
PACKAGE_MARKER = "__init__.py"
JS_RETRY_CONFIG = re.compile(r"^(?:playwright|vitest)\.config\.[cm]?[jt]s$")
PY_RETRY_CONFIGS = frozenset({"pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini"})
OWN_SUITE_SEGMENT = "/.claude/tests/"
MAX_ENCLOSING_BLOCKS = 32
MAX_ANCESTOR_DIRS = 40
HEADER_WINDOW = 400

FAKE_TIMERS = (
    "`jest.useFakeTimers()` fakes `nextTick` and `setImmediate`, which stalls database and socket "
    "clients: pass `doNotFake: ['nextTick', 'setImmediate']`"
)
BEFORE_ALL = "rows seeded in `beforeAll` are shared by every test in the file, so order decides the result: seed them in `beforeEach` or in the test"
NOW_ID = (
    "`Date.now()` is not unique: two calls in one millisecond collide; use `randomUUID`"
)
VIRTUAL = "`{package}` is installed, so a virtual mock of it loses to the real module another file already loaded: drop `virtual: true`"


def _suffix(path: str) -> str:
    return PurePosixPath(path.lower()).suffix


def is_test_source(path: str) -> bool:
    name = PurePosixPath(path).name
    if _suffix(path) not in JS_SUFFIXES | {PY_SUFFIX} or name == PACKAGE_MARKER:
        return False
    if name == "conftest.py" or (name.startswith("test_") and name.endswith(PY_SUFFIX)):
        return True
    return is_test_file(Path(path))


def _retry_config_kind(path: str) -> str | None:
    name = PurePosixPath(path).name
    if JS_RETRY_CONFIG.match(name):
        return "js"
    return "py" if name in PY_RETRY_CONFIGS else None


def applies_to(path: str) -> bool:
    if OWN_SUITE_SEGMENT in path.replace("\\", "/"):
        return False
    return is_test_source(path) or _retry_config_kind(path) is not None


DB_RECEIVER = re.compile(
    r"(?:\b(?:db|tx|trx|database|drizzle|conn|connection)|[\w$]*(?:[Dd]atabase|Db|DB|Tx)\(\s*\))\s*$"
)
TABLE_ARGUMENT = re.compile(r"^(?:schema\.\w+|tables?\.\w+|\w+Table)$")
JS_TABLE_WRITE = re.compile(
    r"\.\s*(?P<verb>delete|update)\(\s*(?P<target>[\w$.]+)\s*\)"
)


def _js_table_writes(source: Source) -> Iterator[Hit]:
    for match in JS_TABLE_WRITE.finditer(source.masked):
        receiver = source.masked[
            max(0, match.start() - RECEIVER_WINDOW) : match.start()
        ]
        if not (
            TABLE_ARGUMENT.match(match.group("target")) or DB_RECEIVER.search(receiver)
        ):
            continue
        if "where" in chain_after(source.masked, match.end()):
            continue
        call = f"{match.group('verb')}({match.group('target')})"
        yield (
            match.start(),
            f"`{call}` with no `where` changes every row of the table: {WRITE_FIX}",
            True,
        )


PRISMA_BULK = re.compile(r"\.\s*(?P<verb>deleteMany|updateMany)\s*\(")


def _prisma_bulk(source: Source) -> Iterator[Hit]:
    for match in PRISMA_BULK.finditer(source.masked):
        if re.search(r"\bwhere\s*:", arguments(source.masked, match.end() - 1)):
            continue
        verb = match.group("verb")
        yield (
            match.start(),
            f"`{verb}` with no `where` changes every row of the table: {WRITE_FIX}",
            True,
        )


TEST_CALLBACK = re.compile(
    r"\b(?:it|test|beforeEach|afterEach|beforeAll|afterAll)(?:\.(?:only|skip|concurrent|serial))*\s*\("
    r"[^()]*?(?:\(\s*[^()]*\)\s*=>|\w+\s*=>|function\s*\w*\s*\([^()]*\))\s*$"
)
LOOP_HEADER = re.compile(
    r"(?:\b(?:for(?:\s+await)?|while)\s*\((?:[^()]|\([^()]*\))*\)|\bdo)\s*$"
)
CONTROL_HEADER = re.compile(
    r"(?:\b(?:if|switch|catch|with)\s*\((?:[^()]|\([^()]*\))*\)|\belse|\btry|\bfinally)\s*$"
)
FUNCTION_HEADER = re.compile(r"(?:=>|\)(?:\s*:\s*[^(){};]+)?)\s*$")


def _enclosing_blocks(text: str, position: int) -> Iterator[int]:
    depth, found = 0, 0
    for index in range(position - 1, -1, -1):
        if found >= MAX_ENCLOSING_BLOCKS:
            return
        if text[index] == "}":
            depth += 1
        elif text[index] == "{" and depth > 0:
            depth -= 1
        elif text[index] == "{":
            found += 1
            yield index


def _js_test_level(masked: str, position: int) -> bool:
    for start in _enclosing_blocks(masked, position):
        header = " ".join(masked[max(0, start - HEADER_WINDOW) : start].split())
        if TEST_CALLBACK.search(header):
            return True
        if LOOP_HEADER.search(header):
            return False
        if CONTROL_HEADER.search(header):
            continue
        if FUNCTION_HEADER.search(header):
            return False
    return False


JS_WAIT = re.compile(
    r"\bsetTimeout\s*\(|(?<![\w.$])(?:sleep|delay|wait|pause)\s*\(|\bwaitForTimeout\s*\(|\bcy\.wait\s*\("
)


AWAITED_CALL = re.compile(r"\bawait\s+(?:[\w$]+\s*\.\s*)*$")
AWAITED_PROMISE = re.compile(
    r"\bawait\s+new\s+Promise\s*(?:<[^<>]*>)?\(\s*(?:\(\s*[\w$]*\s*\)|[\w$]+)\s*=>\s*\{?\s*$"
)
STATEMENT_START = re.compile(r"(?:^|[;{}])\s*$")


def _awaited_or_scheduled(masked: str, position: int) -> bool:
    before = masked[max(0, position - HEADER_WINDOW) : position]
    return any(
        pattern.search(before)
        for pattern in (AWAITED_CALL, AWAITED_PROMISE, STATEMENT_START)
    )


def _js_waits(source: Source) -> Iterator[Hit]:
    for match in JS_WAIT.finditer(source.masked):
        amount = positive(last_argument(source.masked, match.end() - 1))
        if amount is None or not _awaited_or_scheduled(source.masked, match.start()):
            continue
        if not _js_test_level(source.masked, match.start()):
            continue
        yield (
            match.start(),
            f"a fixed {amount} ms wait races the code under test on a slow runner: {WAIT_FIX}",
            True,
        )


JS_EXPECT = re.compile(r"\bexpect\s*\(")
JS_BUDGET_TAIL = re.compile(r"\s*\.\s*(?:not\s*\.\s*)?toBeLessThan(?:OrEqual)?\s*\(")
ELAPSED = re.compile(
    r"performance\.now|Date\.now|hrtime|\w*(?:elapsed|duration|took|latency)\w*",
    re.IGNORECASE,
)


def _js_budgets(source: Source) -> Iterator[Hit]:
    for match in JS_EXPECT.finditer(source.masked):
        end = close_paren(source.masked, match.end() - 1)
        if JS_BUDGET_TAIL.match(source.masked, end) and ELAPSED.search(
            arguments(source.masked, match.end() - 1)
        ):
            yield match.start(), BUDGET, True


FAKE_TIMERS_CALL = re.compile(r"\bjest\.useFakeTimers\s*\(")
REAL_IO_PATH = re.compile(r"\.(?:integration|e2e)\.|/integration/|/e2e/")
REAL_IO_IMPORT = re.compile(
    r"from\s+[\"'](?:pg|postgres|ioredis|redis|@prisma/client|supertest|mongoose|knex|kysely|typeorm|"
    r"sequelize|drizzle-orm[^\"']*|[^\"']*/(?:db|database)(?:/[^\"']*)?|@repo/database[^\"']*)[\"']"
)


def _fake_timers(source: Source) -> Iterator[Hit]:
    if not (REAL_IO_PATH.search(source.path) or REAL_IO_IMPORT.search(source.raw)):
        return
    for match in FAKE_TIMERS_CALL.finditer(source.masked):
        if "doNotFake" not in arguments(source.masked, match.end() - 1):
            yield match.start(), FAKE_TIMERS, True


BEFORE_ALL_CALL = re.compile(r"\bbeforeAll\s*\(")
ROW_SEED = re.compile(
    r"\.\s*(?:insert|createMany|upsert|bulkCreate)\s*\(|\bprisma\.\w+\.create\s*\("
    r"|\b(?:seed[A-Z]\w*|createTest(?!App|Server|Client|Harness|Context|Router)[A-Z]\w*)\s*\("
)


def _before_all_seeds(source: Source) -> Iterator[Hit]:
    for match in BEFORE_ALL_CALL.finditer(source.masked):
        if ROW_SEED.search(arguments(source.masked, match.end() - 1)):
            yield match.start(), BEFORE_ALL, True


JS_MOCK = re.compile(r"\bjest\.mock\s*\(")
MODULE_NAME = re.compile(r"\(\s*([\"'`])(?P<name>[^\"'`]+)\1")


def _package_dir(name: str) -> str:
    parts = name.split("/")
    return "/".join(parts[:2]) if name.startswith("@") else parts[0]


def _installed(path: str, name: str) -> bool:
    folder = Path(path).parent
    for directory in [folder, *folder.parents][:MAX_ANCESTOR_DIRS]:
        if (directory / "node_modules" / _package_dir(name) / "package.json").is_file():
            return True
    return False


def _virtual_mocks(source: Source) -> Iterator[Hit]:
    for match in JS_MOCK.finditer(source.masked):
        if not re.search(
            r"\bvirtual\s*:\s*true\b", arguments(source.masked, match.end() - 1)
        ):
            continue
        named = MODULE_NAME.match(source.raw, match.end() - 1)
        if named is None or named.group("name").startswith((".", "/")):
            continue
        if _installed(source.path, named.group("name")):
            yield match.start(), VIRTUAL.format(package=named.group("name")), True


JS_READ = re.compile(
    r"\.\s*(?:findMany|count|findFirst)\(\s*(?:\{\s*\})?\s*\)|\$count\(\s*[\w.]+\s*\)"
)
JS_FROM = re.compile(r"\.\s*from\(\s*(?:schema\.\w+|\w+Table)\s*\)")


def _js_reads(source: Source) -> Iterator[Hit]:
    for match in JS_READ.finditer(source.masked):
        yield match.start(), READ, False
    for match in JS_FROM.finditer(source.masked):
        if not {"where", "innerJoin"} & set(chain_after(source.masked, match.end())):
            yield match.start(), READ, False


NOW_IDENTITY = re.compile(r"\$\{\s*Date\.now\(\)\s*\}")


def _now_identities(source: Source) -> Iterator[Hit]:
    for match in NOW_IDENTITY.finditer(source.raw):
        yield match.start(), NOW_ID, False


JS_DETECTORS: tuple[Detector, ...] = (
    _js_table_writes,
    _prisma_bulk,
    sql_whole_table,
    pattern_hits(
        re.compile(r"\.\s*(?:flushdb|flushall|flushDb|flushAll)\s*\("), FLUSH, False
    ),
    pattern_hits(
        re.compile(
            r"\bjest\.retryTimes\s*\(|\.configure\(\s*\{[^}]*\bretries\s*:|\bthis\.retries\s*\("
        ),
        RETRY,
        True,
    ),
    pattern_hits(re.compile(r"\bMath\.random\s*\("), RANDOM, True),
    _js_waits,
    _js_budgets,
    _fake_timers,
    _before_all_seeds,
    _virtual_mocks,
    _js_reads,
    seeded_identities(
        re.compile(
            r"\b(?:id|[a-z]\w*Id|email|username|userName|slug|externalId|idempotencyKey|token)\s*:\s*"
            r"(?:String\(\s*)?faker\.\w+\.\w+\("
        )
    ),
    _now_identities,
)
CONFIG_DETECTORS: dict[str, Detector] = {
    "js": pattern_hits(
        re.compile(r"\bretr(?:y|ies)\s*:\s*(?!0\b)[^\s,}]"), RETRY, True
    ),
    "py": pattern_hits(
        re.compile(r"--reruns\b|^\s*reruns\s*=", re.MULTILINE), RETRY, True
    ),
}


def _source(edit: Edit, style: CommentStyle | None) -> Source:
    masked = edit.text if style is None else "\n".join(mask_source(edit.text, style))
    return Source(edit.path, edit.text, masked)


def _plan(path: str) -> tuple[CommentStyle | None, Sequence[Detector]]:
    if not is_test_source(path):
        kind = _retry_config_kind(path)
        if kind is None:
            return None, ()
        return (CommentStyle.C if kind == "js" else None), (CONFIG_DETECTORS[kind],)
    if _suffix(path) == PY_SUFFIX:
        return CommentStyle.HASH, PY_DETECTORS
    return CommentStyle.C, JS_DETECTORS


def find(edit: Edit) -> tuple[Finding, ...]:
    style, detectors = _plan(edit.path)
    if not detectors:
        return ()
    source = _source(edit, style)
    hits = sorted(hit for detector in detectors for hit in detector(source))
    return tuple(
        Finding(
            line=source.raw.count("\n", 0, position) + 1,
            message=message,
            blocking=blocking,
        )
        for position, message, blocking in hits
    )
