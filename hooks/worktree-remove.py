#!/usr/bin/env python3
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lib.hook_input import read_advisory_payload  # noqa: E402
from _lib.worktree_location import REMOVE_TIMEOUT_S, main_root, run_git  # noqa: E402

HOOK: Final = "worktree-remove"
FAILURE_CODE: Final = 2
WORKTREE_LINE: Final = "worktree "
BRANCH_LINE: Final = "branch refs/heads/"


class RemoveError(Exception):
    pass


def _branch_of(root: Path, path: Path) -> str | None:
    listing = run_git(str(root), "worktree", "list", "--porcelain").stdout
    for block in listing.split("\n\n"):
        lines = block.splitlines()
        if f"{WORKTREE_LINE}{path}" in lines:
            found = [
                line.removeprefix(BRANCH_LINE)
                for line in lines
                if line.startswith(BRANCH_LINE)
            ]
            return found[0] if found else None
    return None


def _remove(payload: dict[str, object]) -> None:
    raw = payload.get("worktree_path")
    if not isinstance(raw, str) or not raw:
        raise RemoveError("the payload carries no worktree_path")
    path = Path(os.path.realpath(raw))
    if not path.exists():
        return
    root = main_root(str(path))
    if root is None:
        raise RemoveError(f"{path} is not inside a git repository")
    branch = _branch_of(root, path)
    removed = run_git(
        str(root), "worktree", "remove", str(path), timeout=REMOVE_TIMEOUT_S
    )
    if removed.returncode != 0:
        raise RemoveError(f"kept {path}: {removed.stderr.strip()}")
    if branch is not None:
        _delete_branch(root, branch)
    run_git(str(root), "worktree", "prune")


def _delete_branch(root: Path, branch: str) -> None:
    deleted = run_git(str(root), "branch", "-d", branch)
    if deleted.returncode != 0:
        sys.stderr.write(f"{HOOK}: kept branch {branch}: {deleted.stderr.strip()}\n")


def main() -> int:
    try:
        _remove(read_advisory_payload(HOOK))
    except RemoveError as error:
        sys.stderr.write(f"{HOOK}: {error}\n")
        return FAILURE_CODE
    return 0


if __name__ == "__main__":
    sys.exit(main())
