#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

AGREED: Final = 0
MISMATCH: Final = 1
UNUSABLE: Final = 2
MIN_SOURCES: Final = 2
C_SUFFIXES: Final = (".c", ".h", ".cc", ".cpp", ".hpp")
RTL_SUFFIXES: Final = (".v", ".sv", ".vh", ".svh")
RTL_CASE: Final = re.compile(r"^\s*\d+'h([0-9a-fA-F_]+)\s*:", re.MULTILINE)
TABLE_CELL: Final = re.compile(r"^\|\s*`?0x([0-9a-fA-F]+)`?\s*\|", re.MULTILINE)
CSV_VALUE: Final = re.compile(r"^\s*\"?0x([0-9a-fA-F]+)\"?\s*,", re.MULTILINE)


class SourceError(ValueError):
    pass


def _patterns(path: Path, prefix: str) -> tuple[re.Pattern[str], ...]:
    name = re.escape(prefix) + r"\w+"
    if path.suffix in C_SUFFIXES:
        define = rf"^\s*#\s*define\s+{name}\s+\(?0x([0-9a-fA-F]+)"
        member = rf"^\s*{name}\s*=\s*0x([0-9a-fA-F]+)"
        return (re.compile(define, re.MULTILINE), re.compile(member, re.MULTILINE))
    if path.suffix in RTL_SUFFIXES:
        parameter = rf"\b{name}\s*=\s*\d+'h([0-9a-fA-F_]+)"
        define = rf"`define\s+{name}\s+\d+'h([0-9a-fA-F_]+)"
        return (re.compile(parameter), re.compile(define), RTL_CASE)
    if path.suffix == ".md":
        return (TABLE_CELL,)
    if path.suffix == ".csv":
        return (CSV_VALUE,)
    raise SourceError(f"{path}: unknown source type {path.suffix}")


def opcodes(path: Path, prefix: str) -> frozenset[int]:
    text = path.read_text(encoding="utf-8")
    found = frozenset(
        int(match.group(1).replace("_", ""), 16)
        for pattern in _patterns(path, prefix)
        for match in pattern.finditer(text)
    )
    if not found:
        raise SourceError(f"{path}: no opcode found, so it was not compared")
    return found


def mismatches(
    sources: Mapping[str, frozenset[int]], ignored: frozenset[int]
) -> list[str]:
    every = frozenset().union(*sources.values()) - ignored
    rows = [
        (value, [name for name, values in sources.items() if value not in values])
        for value in sorted(every)
    ]
    return [
        f"0x{value:02X} absent from {', '.join(absent)}"
        for value, absent in rows
        if absent
    ]


def _arguments(arguments: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fail when an opcode is missing from any source of a protocol."
    )
    parser.add_argument("--prefix", required=True, help="constant prefix, as in OP_")
    parser.add_argument("--ignore", action="append", default=[], help="value to skip")
    parser.add_argument("sources", nargs="+", type=Path)
    parsed = parser.parse_args(arguments)
    if len(parsed.sources) < MIN_SOURCES:
        parser.error("name at least two sources")
    return parsed


def main(arguments: Sequence[str]) -> int:
    parsed = _arguments(arguments)
    ignored = frozenset(int(value, 16) for value in parsed.ignore)
    try:
        sources = {path.name: opcodes(path, parsed.prefix) for path in parsed.sources}
    except SourceError as error:
        print(error)
        return UNUSABLE
    rows = mismatches(sources, ignored)
    if rows:
        print("\n".join(rows))
        return MISMATCH
    agreed = len(frozenset().union(*sources.values()) - ignored)
    print(f"{agreed} opcodes agree in {len(sources)} sources")
    return AGREED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
