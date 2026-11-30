from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _helpers.raising import raising  # noqa: E402

from _lib import rtl_lint  # noqa: E402
from _lib.rtl_lint import is_rtl, lint_findings, slack_findings  # noqa: E402

STUB = """#!/usr/bin/env python3
import os, sys
path = sys.argv[-1]
for number, line in enumerate(open(path), start=1):
    if "narrow" in line:
        print(f"%Warning-WIDTHTRUNC: {path}:{number}:9: Operator expects 4 bits")
    if "missing" in line:
        print(f"%Error: {path}:{number}:3: Cannot find file containing module: 'm'")
print("%Warning-UNUSEDSIGNAL: child.sv:1:26: Signal is not used: 'z'")
print("%Error: Exiting due to 1 error(s)")
sys.exit(int(os.environ.get("STUB_EXIT", "1")))
"""


def _git(root: Path, *args: str) -> None:
    isolated = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    identity = ("-c", "user.name=a", "-c", "user.email=a@b.c")
    subprocess.run(
        ["git", "-C", str(root), *identity, *args],
        check=True,
        timeout=30,
        capture_output=True,
        env={**os.environ, **isolated},
    )


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "board"
    root.mkdir()
    _git(root, "init", "-q")
    return root


@pytest.fixture
def verilator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    binaries = tmp_path / "bin"
    binaries.mkdir()
    stub = binaries / "verilator"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binaries}{os.pathsep}{os.environ['PATH']}")


def _commit(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(root, "add", "-f", name)
    _git(root, "commit", "-q", "-m", "x")
    return path


def test_only_a_warning_the_last_commit_lacks_is_reported(checkout, verilator):
    # Arrange
    path = _commit(checkout, "top.sv", "narrow\nmissing\n")
    path.write_text("other\nnarrow\nmissing\nnarrow\n", encoding="utf-8")

    # Act
    found = lint_findings(path)

    # Assert
    assert found == (f"{path}:4 [verilator WIDTHTRUNC] Operator expects 4 bits",)


def test_a_new_file_reports_every_warning(checkout, verilator):
    # Arrange
    path = checkout / "top.sv"
    path.write_text("narrow\nmissing\n", encoding="utf-8")

    # Act
    found = lint_findings(path)

    # Assert
    assert len(found) == 2
    assert "[verilator ERROR] Cannot find file" in found[1]


def test_a_clean_change_reports_nothing(checkout, verilator):
    # Arrange
    path = _commit(checkout, "top.sv", "narrow\n")

    # Act
    found = lint_findings(path)

    # Assert
    assert found == ()


def test_a_missing_linter_is_reported(checkout, monkeypatch):
    # Arrange
    path = _commit(checkout, "top.sv", "x\n")
    monkeypatch.setattr(rtl_lint.shutil, "which", lambda _name: None)

    # Act
    found = lint_findings(path)

    # Assert
    assert found == (
        f"{path}: verilator is not installed; run `brew install verilator`",
    )


@pytest.mark.parametrize(
    "error", [OSError("no"), rtl_lint.subprocess.TimeoutExpired("verilator", 1)]
)
def test_a_linter_that_does_not_run_is_reported(
    checkout, verilator, monkeypatch, error
):
    # Arrange
    path = checkout / "top.sv"
    path.write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(rtl_lint.subprocess, "run", raising(error))

    # Act
    found = lint_findings(path)

    # Assert
    assert found[0].startswith(f"{path}: verilator did not run")


def test_every_warning_is_new_when_git_does_not_start(checkout, verilator, monkeypatch):
    # Arrange
    path = _commit(checkout, "top.sv", "narrow\n")
    real_run = subprocess.run

    def without_git(argv, **options):
        if argv[0] == "git":
            raise OSError("no git")
        return real_run(argv, **options)

    monkeypatch.setattr(rtl_lint.subprocess, "run", without_git)

    # Act
    found = lint_findings(path)

    # Assert
    assert len(found) == 1


def test_a_linter_that_crashes_is_reported(checkout, verilator, monkeypatch):
    # Arrange
    path = checkout / "top.sv"
    path.write_text("x\n", encoding="utf-8")
    monkeypatch.setenv("STUB_EXIT", "139")

    # Act
    found = lint_findings(path)

    # Assert
    assert found == (f"{path}: verilator exited 139",)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("a.v", True), ("a.SV", True), ("a.vhd", False), ("a.c", False)],
)
def test_verilog_is_what_the_linter_reads(name, expected):
    # Arrange
    path = Path(name)

    # Act
    result = is_rtl(path)

    # Assert
    assert result is expected


def _manifest(slack: object) -> str:
    return json.dumps({"worst_timing_slack_ns": slack, "nested": {"size": 3}})


@pytest.mark.parametrize(
    ("before", "after", "text"),
    [
        ("-3.063", "-4.059", "-4.059 ns, worse than -3.063 ns at the last commit"),
        (-1, -1, "-1 ns, the last commit has -1 ns"),
    ],
)
def test_negative_slack_is_reported_beside_its_baseline(checkout, before, after, text):
    # Arrange
    name = "fpga/outflow/build-manifest.json"
    path = _commit(checkout, name, _manifest(before))
    path.write_text(_manifest(after), encoding="utf-8")
    source = _commit(checkout, "fpga/top.sv", "x\n") if before == after else path

    # Act
    found = slack_findings(source)

    # Assert
    assert [item.text.split(": ", 1)[1] for item in found] == [
        f"worst_timing_slack_ns is {text}"
    ]
    assert found[0].worse is (before != after)


@pytest.mark.parametrize("text", ["not json", "[]", _manifest("0.2"), _manifest("n/a")])
def test_a_manifest_without_negative_slack_is_quiet(checkout, text):
    # Arrange
    path = _commit(checkout, "fpga/outflow/manifest.json", text)

    # Act
    found = slack_findings(path)

    # Assert
    assert found == ()


def test_a_manifest_with_no_earlier_version_says_so(checkout):
    # Arrange
    path = checkout / "fpga" / "outflow" / "manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(_manifest("-2"), encoding="utf-8")
    _git(checkout, "add", "-f", ".")

    # Act
    found = slack_findings(path)

    # Assert
    assert found[0].text.endswith("-2 ns, with no recorded baseline")


def test_a_file_outside_a_repository_has_no_manifest(tmp_path):
    # Arrange
    path = tmp_path / "top.sv"
    path.write_text("x\n", encoding="utf-8")

    # Act
    found = slack_findings(path)

    # Assert
    assert found == ()
