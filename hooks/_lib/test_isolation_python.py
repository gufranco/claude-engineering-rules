from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .test_isolation_text import (
    BUDGET,
    READ,
    RANDOM,
    RETRY,
    FLUSH,
    WAIT_FIX,
    WRITE_FIX,
    Detector,
    Hit,
    Source,
    chain_after,
    pattern_hits,
    positive,
    seeded_identities,
    sql_whole_table,
)


PY_QUERY_WRITE = re.compile(
    r"\.query\(\s*(?P<model>[\w.]+)\s*\)\s*\.\s*(?P<verb>delete|update)\("
)
PY_MANAGER_WRITE = re.compile(
    r"\.objects\.(?P<call>all\(\s*\)\s*\.\s*(?:delete|update)|update)\("
)
PY_STATEMENT_WRITE = re.compile(
    r"(?<![\w.])(?P<verb>delete|update)\(\s*(?P<model>[A-Z]\w*)\s*\)"
)


def _python_orm_writes(source: Source) -> Iterator[Hit]:
    for match in PY_QUERY_WRITE.finditer(source.masked):
        call = f"query({match.group('model')}).{match.group('verb')}()"
        yield (
            match.start(),
            f"`{call}` changes every row of the table: {WRITE_FIX}",
            True,
        )
    for match in PY_MANAGER_WRITE.finditer(source.masked):
        call = "objects." + re.sub(r"\s+", "", match.group("call")) + "()"
        yield (
            match.start(),
            f"`{call}` changes every row of the table: {WRITE_FIX}",
            True,
        )
    for match in PY_STATEMENT_WRITE.finditer(source.masked):
        if "where" in chain_after(source.masked, match.end()):
            continue
        call = f"{match.group('verb')}({match.group('model')})"
        yield (
            match.start(),
            f"`{call}` with no `where` changes every row of the table: {WRITE_FIX}",
            True,
        )


PY_WAIT = re.compile(r"\b(?:time|asyncio)\.sleep\(\s*(?P<amount>[\d_.]+)\s*\)")
PY_LOOP = re.compile(r"^(?:async\s+)?(?:while|for)\b")
PY_TEST_DEF = re.compile(r"^(?:async\s+)?def\s+test")
PY_SCOPE_END = re.compile(r"^(?:async\s+)?def\b|^class\b")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def py_test_level(lines: Sequence[str], index: int) -> bool:
    current = _indent(lines[index])
    for line in reversed(lines[:index]):
        stripped = line.strip()
        if not stripped or _indent(line) >= current:
            continue
        current = _indent(line)
        if PY_LOOP.match(stripped):
            return False
        if PY_TEST_DEF.match(stripped):
            return True
        if PY_SCOPE_END.match(stripped):
            return False
    return False


def _py_waits(source: Source) -> Iterator[Hit]:
    lines = source.masked.split("\n")
    for match in PY_WAIT.finditer(source.masked):
        amount = positive(match.group("amount"))
        line_index = source.masked.count("\n", 0, match.start())
        if amount is None or not py_test_level(lines, line_index):
            continue
        yield (
            match.start(),
            f"a fixed {amount} s wait races the code under test on a slow runner: {WAIT_FIX}",
            True,
        )


PY_BUDGET = re.compile(
    r"\bassert\b[^\n]*?(?:time\.(?:perf_counter|monotonic|time)\(\)|\b\w*(?:elapsed|duration|took|latency)\w*\b)[^\n]*?<"
)
PY_DETECTORS: tuple[Detector, ...] = (
    sql_whole_table,
    _python_orm_writes,
    pattern_hits(re.compile(r"\.\s*(?:flushdb|flushall)\s*\("), FLUSH, False),
    pattern_hits(
        re.compile(r"@(?:pytest\.mark\.)?flaky\b|(?<!@)\bpytest\.mark\.flaky\b"),
        RETRY,
        True,
    ),
    pattern_hits(
        re.compile(
            r"(?<![\w.])random\.(?:random|randint|choice|choices|shuffle|uniform|randrange|sample|getrandbits)\s*\("
        ),
        RANDOM,
        True,
    ),
    _py_waits,
    pattern_hits(PY_BUDGET, BUDGET, True),
    pattern_hits(
        re.compile(
            r"\.objects\.(?:all|count)\(\s*\)(?!\s*\.\s*(?:delete|update)\()"
            r"|\.query\(\s*[\w.]+\s*\)\s*\.\s*(?:all|count)\("
        ),
        READ,
        False,
    ),
    seeded_identities(
        re.compile(
            r"\b(?:id|\w+_id|email|username|slug|token|idempotency_key)\s*=\s*(?:fake|faker)\.\w+\("
        )
    ),
)
