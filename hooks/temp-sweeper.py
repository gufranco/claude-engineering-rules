#!/usr/bin/env python3
from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Final

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lib.bypass import is_bypassed  # noqa: E402
from _lib.hook_input import read_advisory_payload  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402
from _lib.temp_sweep import DAY_S, layout_from, plan, remove  # noqa: E402
from _lib.worktree_location import main_root, run_git  # noqa: E402

HOOK: Final = "temp-sweeper"
ENV_DISABLE: Final = "TEMP_SWEEPER_DISABLE"
SWEEP_FLAG: Final = "--sweep"
INTERVAL_S: Final = DAY_S
STAMP_NAME: Final = "temp-sweeper.stamp"
LOG_NAME: Final = "temp-sweeper.log"
LOCK_NAME: Final = "temp-sweeper.lock"


def _cache() -> Path:
    return Path(os.environ.get("HOME", "")) / ".claude" / "cache"


def _due(stamp: Path) -> bool:
    return not stamp.exists() or stamp.stat().st_mtime < time.time() - INTERVAL_S


def _prune(cwd: str) -> None:
    root = main_root(cwd)
    if root is not None:
        run_git(str(root), "worktree", "prune")


def _spawn(log: Path) -> None:
    with log.open("w", encoding="utf-8") as handle:
        subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), SWEEP_FLAG],
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=handle,
            start_new_session=True,
        )


def _sweep() -> int:
    _cache().mkdir(parents=True, exist_ok=True)
    with (_cache() / LOCK_NAME).open("w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("another sweep is running; this one exits")
            return 0
        removed, failures = remove(
            plan(layout_from(os.environ, os.getuid()), time.time())
        )
    for path in removed:
        print(f"removed {path}")
    for failure in failures:
        print(f"failed {failure}")
    return 0


def main(argv: list[str]) -> int:
    if argv[1:] == [SWEEP_FLAG]:
        return _sweep()
    if os.environ.get(ENV_DISABLE) == "1" or is_bypassed(HOOK) or not should_run(HOOK):
        return 0
    payload = read_advisory_payload(HOOK)
    _prune(str(payload.get("cwd") or os.getcwd()))
    stamp = _cache() / STAMP_NAME
    if not _due(stamp):
        return 0
    _cache().mkdir(parents=True, exist_ok=True)
    stamp.touch()
    _spawn(_cache() / LOG_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
