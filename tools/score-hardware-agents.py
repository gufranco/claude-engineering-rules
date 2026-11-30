#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, TypedDict

CORPUS: Final = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "hardware-corpus"
)
STORED_SUFFIX: Final = ".txt"
USAGE: Final = "usage: score-hardware-agents.py stage|score <agent> <path>"
PASSED: Final = 0
MISSED: Final = 1
UNUSABLE: Final = 2


class Defect(TypedDict):
    id: str
    file: str
    keywords: list[str]


class Expectation(TypedDict):
    folder: str
    defects: list[Defect]


def expectations() -> dict[str, Expectation]:
    data: dict[str, Expectation] = json.loads(
        (CORPUS / "expected.json").read_text(encoding="utf-8")
    )
    return data


def stage(agent: str, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    folder = CORPUS / expectations()[agent]["folder"]
    for source in sorted(folder.glob(f"*{STORED_SUFFIX}")):
        name = source.name.removesuffix(STORED_SUFFIX)
        (target / name).write_text(source.read_text("utf-8"), encoding="utf-8")


def _text(finding: Mapping[str, object]) -> str:
    return " ".join(str(value) for value in finding.values()).lower()


def _names(defect: Defect, finding: Mapping[str, object]) -> bool:
    text = _text(finding)
    located = defect["file"].lower() in text
    return located and any(word.lower() in text for word in defect["keywords"])


def missed_defects(agent: str, findings: Sequence[Mapping[str, object]]) -> list[str]:
    return [
        defect["id"]
        for defect in expectations()[agent]["defects"]
        if not any(_names(defect, finding) for finding in findings)
    ]


def _report(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def score(agent: str, path: Path) -> int:
    report = _report(path)
    findings = report.get("findings")
    if not isinstance(findings, list) or "notReadInFull" not in report:
        print("the report is not the agent's JSON, or does not list notReadInFull")
        return UNUSABLE
    missed = missed_defects(agent, findings)
    total = len(expectations()[agent]["defects"])
    print(f"{agent}: {total - len(missed)} of {total}; missed: {missed or 'none'}")
    return MISSED if missed else PASSED


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 3 or arguments[0] not in ("stage", "score"):
        print(USAGE)
        return UNUSABLE
    verb, agent, path = arguments
    if verb == "score":
        return score(agent, Path(path))
    stage(agent, Path(path))
    print(f"staged {agent} corpus in {path}")
    return PASSED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
