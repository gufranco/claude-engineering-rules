#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lib.bypass import is_bypassed  # noqa: E402
from _lib.hook_input import read_advisory_payload  # noqa: E402
from _lib.hook_profile import should_run  # noqa: E402

HOOK_NAME: Final[str] = "host-health-check"
ENV_DISABLE: Final[str] = "HOST_HEALTH_CHECK_DISABLE"
CALL_TIMEOUT_S: Final[float] = 5.0
SWAP_ALERT_RATIO: Final[float] = 0.75
SWAP_FIELDS: Final[re.Pattern[str]] = re.compile(
    r"total = ([\d.]+)M\s+used = ([\d.]+)M"
)


def _swap_usage() -> str:
    if shutil.which("sysctl") is None:
        return ""
    try:
        done = subprocess.run(
            ["sysctl", "-n", "vm.swapusage"],
            capture_output=True,
            text=True,
            timeout=CALL_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout


def swap_note(usage: str) -> str | None:
    match = SWAP_FIELDS.search(usage)
    if match is None or float(match.group(1)) == 0.0:
        return None
    ratio = float(match.group(2)) / float(match.group(1))
    if ratio < SWAP_ALERT_RATIO:
        return None
    return (
        f"Swap is {ratio:.0%} used. Run heavy builds and test suites one at a time, "
        "and stop containers nothing is waiting on."
    )


def main() -> int:
    if (
        os.environ.get(ENV_DISABLE) == "1"
        or is_bypassed(HOOK_NAME)
        or not should_run(HOOK_NAME)
    ):
        return 0
    read_advisory_payload(HOOK_NAME)
    note = swap_note(_swap_usage())
    if note is not None:
        context = {"hookEventName": "SessionStart", "additionalContext": note}
        sys.stdout.write(json.dumps({"hookSpecificOutput": context}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
