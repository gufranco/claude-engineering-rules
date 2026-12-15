from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

MAX_CHAIN_LINKS = 24
RECEIVER_WINDOW = 80

WRITE_FIX = "scope it with a `where` over ids this test created, or give the test a database of its own"
READ_FIX = "filter by ids this test created; code that reads the whole table needs a database of its own"
WAIT_FIX = "wait on the event or state, or poll in a loop with a bounded deadline"
RETRY = "test retries turn a failure into a pass: remove the retry and fix the cause"
RANDOM = "unseeded randomness gives a different test on every run: use the seeded generator, or `randomUUID` for an identity"
BUDGET = "a wall-clock budget fails on a slow runner: move a fake clock instead, and keep performance bounds in a benchmark"
FLUSH = "a cache flush is safe only on a cache database this worker owns; on a shared one, delete keys with this test's prefix"
READ = f"a read over the whole table includes other tests' rows: {READ_FIX}"
SEEDED_ID = "an identity from the seeded generator repeats on every run and collides with leftovers and other files: use `randomUUID`"

Hit = tuple[int, str, bool]


@dataclass(frozen=True, slots=True)
class Source:
    path: str
    raw: str
    masked: str


Detector = Callable[[Source], Iterator[Hit]]


def close_paren(text: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(text)


CALL_LINK = re.compile(r"\s*\.\s*(?P<name>[A-Za-z_$][\w$]*)\s*\(")


def chain_after(text: str, index: int) -> tuple[str, ...]:
    names: tuple[str, ...] = ()
    for _ in range(MAX_CHAIN_LINKS):
        link = CALL_LINK.match(text, index)
        if link is None:
            break
        names = (*names, link.group("name"))
        index = close_paren(text, link.end() - 1)
    return names


def arguments(text: str, open_index: int) -> str:
    return text[open_index + 1 : close_paren(text, open_index) - 1]


def last_argument(text: str, open_index: int) -> str:
    depth, start, body = 0, 0, arguments(text, open_index)
    for index, char in enumerate(body):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            start = index + 1
    return body[start:].strip()


NUMBER = re.compile(r"^\d[\d_]*(?:\.\d+)?$")


def positive(literal: str) -> str | None:
    if not NUMBER.match(literal):
        return None
    shown = literal.replace("_", "")
    return shown if float(shown) > 0 else None


def in_literal(source: Source, position: int) -> bool:
    if position >= len(source.masked):
        return False
    return source.masked[position] == " " and source.raw[position] != " "


def pattern_hits(pattern: re.Pattern[str], message: str, blocking: bool) -> Detector:
    def detect(source: Source) -> Iterator[Hit]:
        for match in pattern.finditer(source.masked):
            yield match.start(), message, blocking

    return detect


SQL_WHOLE_TABLE = re.compile(
    r"\bTRUNCATE\s+(?:TABLE\s+)?[\w\"]"
    r"|\bDELETE\s+FROM\s+[\w.\"]+(?![\w.\"])(?!\s*(?:WHERE|USING)\b)"
    r"(?!\s+(?:AS\s+)?\w+\s+(?:WHERE|USING)\b)",
    re.IGNORECASE,
)


SQL_CALL = re.compile(
    r"(?:(?i:[\w$]*(?:query|execute|exec|raw|unsafe|text|run)[\w$]*)\s*\(\s*|\bsql\s*)$"
)
QUOTES = "\"'`"


def _opens_sql_literal(raw: str, position: int) -> bool:
    before = raw[max(0, position - RECEIVER_WINDOW) : position].rstrip()
    return bool(before) and before[-1] in QUOTES and bool(SQL_CALL.search(before[:-1]))


def sql_whole_table(source: Source) -> Iterator[Hit]:
    for match in SQL_WHOLE_TABLE.finditer(source.raw):
        if in_literal(source, match.start()) and _opens_sql_literal(
            source.raw, match.start()
        ):
            keyword = match.group(0).split()[0].upper()
            yield (
                match.start(),
                f"SQL `{keyword}` over a whole table: {WRITE_FIX}",
                True,
            )


SEED_CONTEXT = re.compile(
    r"\bfaker\.seed\(|\bseededFaker\(|\bseed_instance\(|\bFaker\.seed\("
)
INSERT_CONTEXT = re.compile(
    r"\.\s*(?:insert|create|createMany|upsert|add|save|bulk_create|bulkCreate)\s*\(|\bcreateTest[A-Z]"
)


def seeded_identities(pattern: re.Pattern[str]) -> Detector:
    hits = pattern_hits(pattern, SEEDED_ID, False)

    def detect(source: Source) -> Iterator[Hit]:
        if SEED_CONTEXT.search(source.raw) and INSERT_CONTEXT.search(source.raw):
            yield from hits(source)

    return detect
