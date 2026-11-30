from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest
from _helpers.hook_assertions import assert_allowed
from faker import Faker

HOOK = "host-health-check"
fake = Faker()
Faker.seed(7301)
SWAP_TOTAL_MIB = float(fake.random_int(min=4096, max=65536))


def _stub(folder: Path, body: str) -> None:
    path = folder / "sysctl"
    path.write_text(f"{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _swap_line(used_ratio: float) -> str:
    used = SWAP_TOTAL_MIB * used_ratio
    free = SWAP_TOTAL_MIB - used
    return f"total = {SWAP_TOTAL_MIB:.2f}M  used = {used:.2f}M  free = {free:.2f}M  (encrypted)"


@pytest.fixture
def bin_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    return folder


def _env(bin_dir: Path) -> dict[str, str]:
    return {"PATH": f"{bin_dir}:/usr/bin:/bin"}


def _context(stdout: str) -> str:
    return str(json.loads(stdout)["hookSpecificOutput"]["additionalContext"])


def test_warns_when_swap_is_nearly_full(tool_use, run_hook, bin_dir):
    # Arrange
    _stub(bin_dir, f"#!/bin/sh\necho '{_swap_line(0.9)}'")
    payload = tool_use("Bash", {})

    # Act
    result = run_hook(HOOK, payload, env=_env(bin_dir))

    # Assert
    assert_allowed(result)
    assert "Swap is 90% used" in _context(result.stdout)


@pytest.mark.parametrize(
    "body",
    [
        f"#!/bin/sh\necho '{_swap_line(0.2)}'",
        "#!/bin/sh\necho 'total = 0.00M  used = 0.00M'",
        "#!/bin/sh\necho garbled",
        "#!/nonexistent/interpreter",
    ],
)
def test_stays_quiet_when_swap_is_low_empty_unreadable_or_unavailable(
    tool_use, run_hook, bin_dir, body
):
    # Arrange
    _stub(bin_dir, body)
    payload = tool_use("Bash", {})

    # Act
    result = run_hook(HOOK, payload, env=_env(bin_dir))

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


def test_stays_quiet_without_sysctl(tool_use, run_hook, bin_dir):
    # Arrange
    payload = tool_use("Bash", {})

    # Act
    result = run_hook(HOOK, payload, env={"PATH": str(bin_dir)})

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


def test_stays_quiet_when_disabled(tool_use, run_hook, bin_dir):
    # Arrange
    _stub(bin_dir, f"#!/bin/sh\necho '{_swap_line(0.9)}'")
    payload = tool_use("Bash", {})

    # Act
    result = run_hook(
        HOOK, payload, env={**_env(bin_dir), "HOST_HEALTH_CHECK_DISABLE": "1"}
    )

    # Assert
    assert_allowed(result)
    assert result.stdout == ""
