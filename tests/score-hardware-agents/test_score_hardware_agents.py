from __future__ import annotations

import importlib.util
import os
import subprocess
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest
from _helpers.cov_env import apply_coverage_env

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools" / "score-hardware-agents.py"
AGENTS = REPO_ROOT / "agents"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("score_hardware_agents", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_every_expected_agent_and_file_exists(tool):
    # Arrange
    expected = tool.expectations()

    # Act
    missing = [
        (agent, defect["file"])
        for agent, entry in expected.items()
        for defect in entry["defects"]
        if not (tool.CORPUS / entry["folder"] / f"{defect['file']}.txt").is_file()
        or not (AGENTS / f"{agent}.md").is_file()
    ]

    # Assert
    assert missing == []


def test_the_corpus_is_staged_under_its_real_names(tool, tmp_path):
    # Arrange
    target = tmp_path / "work"

    # Act
    tool.stage("rtl-reviewer", target)

    # Assert
    assert (target / "soc.sv").is_file()
    assert list(target.glob("*.txt")) == []
    assert not (target / "expected.json").exists()


def _finding(file: str, message: str) -> dict[str, str]:
    return {"file": f"/work/{file}", "scenario": "", "message": message}


def test_a_defect_counts_only_on_its_file_and_mechanism(tool):
    # Arrange
    findings = [
        _finding(
            "sync_edge.sv", "one register before the edge detector, no synchronizer"
        ),
        _finding("mixer.sv", "arvalid dropped"),
        _finding("other.sv", "saturation"),
    ]

    # Act
    missed = tool.missed_defects("rtl-reviewer", findings)

    # Assert
    assert "single-stage-crossing" not in missed
    assert "saturation" in missed
    assert "handshake-on-ready-alone" in missed


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ('noise {"findings": [], "notReadInFull": []} noise', 1),
        ("no json here", 2),
        ('{"findings": []}', 2),
    ],
)
def test_a_report_with_missing_defects_or_fields_fails(
    tool, tmp_path, capsys, text, code
):
    # Arrange
    report = tmp_path / "report.txt"
    report.write_text(text, encoding="utf-8")

    # Act
    result = tool.main(["score", "rtl-reviewer", str(report)])

    # Assert
    assert result == code
    assert capsys.readouterr().out != ""


def test_a_report_naming_every_defect_passes(tool, tmp_path, capsys):
    # Arrange
    entry = tool.expectations()["bench-evidence-checker"]
    findings = [
        _finding(defect["file"], defect["keywords"][0]) for defect in entry["defects"]
    ]
    body = {"findings": findings, "notReadInFull": []}
    report = tmp_path / "report.txt"
    report.write_text(f"```json\n{json.dumps(body)}\n```", encoding="utf-8")

    # Act
    result = tool.main(["score", "bench-evidence-checker", str(report)])

    # Assert
    assert result == 0
    assert "8 of 8" in capsys.readouterr().out


def test_staging_from_the_command_line_names_the_folder(tool, tmp_path, capsys):
    # Arrange
    target = tmp_path / "bench"

    # Act
    result = tool.main(["stage", "bench-evidence-checker", str(target)])

    # Assert
    assert result == 0
    assert str(target) in capsys.readouterr().out


def test_wrong_usage_is_refused(tool, capsys):
    # Arrange
    arguments = ["score"]

    # Act
    result = tool.main(arguments)

    # Assert
    assert result == 2
    assert "usage" in capsys.readouterr().out


def test_the_command_line_exits_with_the_result():
    # Arrange
    arguments = ["score"]

    # Act
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *arguments],
        capture_output=True,
        text=True,
        timeout=60,
        env=apply_coverage_env(dict(os.environ)),
        check=False,
    )

    # Assert
    assert result.returncode == 2
    assert "usage" in result.stdout
