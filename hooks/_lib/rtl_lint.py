from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .hardware_repository import tracked_files
from .project_scope import repo_root

LINT_TIMEOUT_S: Final = 120
GIT_TIMEOUT_S: Final = 20
RTL_SUFFIXES: Final = (".v", ".sv")
LINT_FLAGS: Final = ("--lint-only", "-Wall", "-Wno-fatal", "-Wno-DECLFILENAME")
ACCEPTED_EXITS: Final = frozenset({0, 1})
REPORT_LINE: Final = re.compile(
    r"^%(?P<kind>Warning-(?P<code>\w+)|Error(?:-(?P<error>\w+))?): "
    r"(?P<path>.+?):(?P<line>\d+):\d+: (?P<message>.+)$",
    re.MULTILINE,
)
MANIFEST_SPECS: Final = (
    "outflow/*manifest*.json",
    "*/outflow/*manifest*.json",
    "output_files/*manifest*.json",
    "*/output_files/*manifest*.json",
)


@dataclass(frozen=True, slots=True)
class Report:
    line: int
    rule: str
    message: str


@dataclass(frozen=True, slots=True)
class SlackFinding:
    text: str
    worse: bool


class LintError(RuntimeError):
    pass


def is_rtl(path: Path) -> bool:
    return path.suffix.lower() in RTL_SUFFIXES


def _head_text(path: Path) -> str | None:
    try:
        shown = subprocess.run(
            ["git", "-C", str(path.parent), "show", f"HEAD:./{path.name}"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return shown.stdout if shown.returncode == 0 else None


def _reports(binary: str, source: Path, library: Path) -> tuple[Report, ...]:
    argv = [binary, *LINT_FLAGS, "-y", str(library), f"+incdir+{library}"]
    try:
        done = subprocess.run(
            [*argv, "+libext+.v+.sv", str(source)],
            cwd=library,
            capture_output=True,
            text=True,
            timeout=LINT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LintError(f"verilator did not run: {error}") from error
    if done.returncode not in ACCEPTED_EXITS:
        raise LintError(f"verilator exited {done.returncode}")
    return tuple(
        Report(int(m["line"]), m["code"] or m["error"] or "ERROR", m["message"])
        for m in REPORT_LINE.finditer(done.stdout + done.stderr)
        if Path(m["path"]).name == source.name
    )


def _baseline(binary: str, path: Path) -> Counter[tuple[str, str]]:
    text = _head_text(path)
    if text is None:
        return Counter()
    with tempfile.TemporaryDirectory(prefix="rtl-lint-") as scratch:
        earlier = Path(scratch) / path.name
        earlier.write_text(text, encoding="utf-8")
        reports = _reports(binary, earlier, path.parent)
    return Counter((report.rule, report.message) for report in reports)


def _fresh(
    reports: tuple[Report, ...], known: Counter[tuple[str, str]]
) -> tuple[Report, ...]:
    seen: Counter[tuple[str, str]] = Counter()
    fresh: list[Report] = []
    for report in reports:
        key = (report.rule, report.message)
        seen = seen + Counter({key: 1})
        fresh = [*fresh, report] if seen[key] > known[key] else fresh
    return tuple(fresh)


def lint_findings(path: Path) -> tuple[str, ...]:
    binary = shutil.which("verilator")
    if binary is None:
        return (f"{path}: verilator is not installed; run `brew install verilator`",)
    try:
        current = _reports(binary, path, path.parent)
        fresh = _fresh(current, _baseline(binary, path)) if current else ()
    except LintError as error:
        return (f"{path}: {error}",)
    return tuple(f"{path}:{r.line} [verilator {r.rule}] {r.message}" for r in fresh)


def _slacks(text: str | None) -> dict[str, float]:
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return {}
    found: dict[str, float] = {}
    for key, value in data.items() if isinstance(data, dict) else ():
        try:
            number = float(value) if "slack" in key else None
        except (TypeError, ValueError):
            number = None
        found = found if number is None else {**found, key: number}
    return found


def _slack_text(now: float, before: float | None) -> str:
    if before is None:
        return f"{now:g} ns, with no recorded baseline"
    if now < before:
        return f"{now:g} ns, worse than {before:g} ns at the last commit"
    return f"{now:g} ns, the last commit has {before:g} ns"


def _manifest_findings(manifest: Path) -> tuple[SlackFinding, ...]:
    current = _slacks(manifest.read_text("utf-8") if manifest.is_file() else None)
    earlier = _slacks(_head_text(manifest))
    return tuple(
        SlackFinding(
            f"{manifest}: {key} is {_slack_text(now, earlier.get(key))}",
            now < earlier.get(key, now),
        )
        for key, now in current.items()
        if now < 0
    )


def slack_findings(path: Path) -> tuple[SlackFinding, ...]:
    root = repo_root(path.parent)
    if root is None:
        return ()
    names = tracked_files(root, *MANIFEST_SPECS)
    return tuple(item for name in names for item in _manifest_findings(root / name))
