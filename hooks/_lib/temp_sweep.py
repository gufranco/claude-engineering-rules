from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

DAY_S: Final = 86_400.0
CLONE_MAX_AGE_S: Final = 3 * DAY_S
LEFTOVER_MAX_AGE_S: Final = 7 * DAY_S
MAX_WALK_DEPTH: Final = 2
MAX_SCAN_BYTES: Final = 8 * 1024 * 1024
DEFAULT_TEMP: Final = "/tmp"
REPO_ANALYSIS: Final = re.compile(r"repo-analysis-[A-Za-z0-9]{6}")
PYTHON_TEMP: Final = re.compile(r"tmp[a-z0-9_]{8}")
SCRATCH_FOLDER: Final = re.compile(r"[0-9]+")
ANY_NAME: Final = re.compile(r".+")
HOME_TEMP: Final = (".cache", "claude-tmp")
SESSION_FOLDER: Final = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)
SCRATCH_ID: Final = re.compile(rb'"scratchpadDirectory":"[^"]*/s/([0-9]+)/')


@dataclass(frozen=True, slots=True)
class Layout:
    temp: Path
    claude_temp: Path
    sessions: Path
    projects: Path
    home_temp: Path


@dataclass(frozen=True, slots=True)
class SweepRule:
    folder: Path
    pattern: re.Pattern[str]
    max_age_s: float


@dataclass(frozen=True, slots=True)
class LiveSessions:
    ids: frozenset[str]
    complete: bool


def layout_from(env: Mapping[str, str], uid: int) -> Layout:
    home = Path(env.get("HOME", ""))
    claude_temp = Path(env.get("CLAUDE_CODE_TMPDIR") or DEFAULT_TEMP) / f"claude-{uid}"
    temp = Path(env.get("TMPDIR") or DEFAULT_TEMP)
    claude = home / ".claude"
    return Layout(
        temp,
        claude_temp,
        claude / "sessions",
        claude / "projects",
        home.joinpath(*HOME_TEMP),
    )


def newest_mtime(path: Path) -> float:
    newest = path.lstat().st_mtime
    level = [path]
    for _ in range(MAX_WALK_DEPTH):
        level = [
            child
            for folder in level
            if folder.is_dir() and not folder.is_symlink()
            for child in folder.iterdir()
        ]
        newest = max([newest, *(child.lstat().st_mtime for child in level)])
    return newest


def _is_stale(path: Path, rule: SweepRule, now: float) -> bool:
    try:
        return newest_mtime(path) < now - rule.max_age_s
    except OSError as error:
        sys.stderr.write(f"temp-sweep: kept {path}, its age is unreadable: {error}\n")
        return False


def _stale(rule: SweepRule, now: float, protected: frozenset[str]) -> list[Path]:
    if not rule.folder.is_dir():
        return []
    return [
        entry
        for entry in sorted(rule.folder.iterdir())
        if rule.pattern.fullmatch(entry.name)
        and entry.name not in protected
        and _is_stale(entry, rule, now)
    ]


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _record(path: Path) -> tuple[int, str] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        sys.stderr.write(f"temp-sweep: unreadable session record {path}: {error}\n")
        return None
    fields: dict[str, object] = data if isinstance(data, dict) else {}
    pid, session = fields.get("pid"), fields.get("sessionId")
    if isinstance(pid, int) and isinstance(session, str):
        return pid, session
    return None


def live_sessions(sessions: Path) -> LiveSessions:
    files = sorted(sessions.glob("*.json")) if sessions.is_dir() else []
    records = [_record(path) for path in files]
    ids = frozenset(entry[1] for entry in records if entry and _pid_alive(entry[0]))
    return LiveSessions(ids, None not in records)


def scratch_id(projects: Path, session_id: str) -> str | None:
    for transcript in sorted(projects.glob(f"*/{session_id}.jsonl")):
        with transcript.open("rb") as handle:
            found = SCRATCH_ID.search(handle.read(MAX_SCAN_BYTES))
        if found:
            return found.group(1).decode()
    return None


def _rules(layout: Layout, scratch_known: bool) -> list[SweepRule]:
    temp = [
        SweepRule(layout.temp, REPO_ANALYSIS, CLONE_MAX_AGE_S),
        SweepRule(layout.temp, PYTHON_TEMP, LEFTOVER_MAX_AGE_S),
        SweepRule(layout.home_temp, ANY_NAME, CLONE_MAX_AGE_S),
    ]
    projects = (
        sorted(layout.claude_temp.glob("-*")) if layout.claude_temp.is_dir() else []
    )
    tasks = [
        SweepRule(folder, SESSION_FOLDER, LEFTOVER_MAX_AGE_S) for folder in projects
    ]
    scratch = [SweepRule(layout.claude_temp / "s", SCRATCH_FOLDER, LEFTOVER_MAX_AGE_S)]
    return [*temp, *tasks, *(scratch if scratch_known else [])]


def plan(layout: Layout, now: float) -> list[Path]:
    live = live_sessions(layout.sessions)
    scratch = [scratch_id(layout.projects, session) for session in sorted(live.ids)]
    known = live.complete and None not in scratch
    protected = live.ids | frozenset(found for found in scratch if found)
    rules = _rules(layout, known)
    return [path for rule in rules for path in _stale(rule, now, protected)]


def _delete(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def remove(paths: Iterable[Path]) -> tuple[list[Path], list[str]]:
    removed: list[Path] = []
    failures: list[str] = []
    for path in paths:
        try:
            _delete(path)
        except OSError as error:
            failures = [*failures, f"{path}: {error}"]
            continue
        removed = [*removed, path]
    return removed, failures
