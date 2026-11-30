from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from _helpers.cov_env import apply_coverage_env

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools" / "protocol-parity.py"

TABLE = "value,name\n0x10,SET\n0x20,DRAW\n"
FIRMWARE = "#define OP_SET 0x10\n#define OP_DRAW 0x20U\n#define TIMEOUT 0x99\n"
RTL = "localparam OP_SET = 8'h10;\ncase (b)\n  8'h20: go;\n  8'hFF: x;\nendcase\n"
DOCUMENT = "| Opcode | Name |\n|---|---|\n| 0x10 | Set |\n| `0x20` | Draw |\n"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("protocol_parity", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sources(tmp_path: Path):
    def _write(**changes: str) -> list[str]:
        texts = {
            "table.csv": TABLE,
            "op.h": FIRMWARE,
            "decoder.sv": RTL.replace("  8'hFF: x;\n", ""),
            "protocol.md": DOCUMENT,
            **{name.replace("__", "."): text for name, text in changes.items()},
        }
        for name, text in texts.items():
            (tmp_path / name).write_text(text, encoding="utf-8")
        return [str(tmp_path / name) for name in texts]

    return _write


def test_matching_sources_pass(tool, sources, capsys):
    # Arrange
    paths = sources()

    # Act
    result = tool.main(["--prefix", "OP_", *paths])

    # Assert
    assert result == 0
    assert "2 opcodes agree in 4 sources" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "text", "value", "absent"),
    [
        ("op__h", FIRMWARE + "#define OP_CRC 0x60\n", "0x60", "decoder.sv"),
        ("decoder__sv", RTL.replace("8'hFF", "8'h61"), "0x61", "op.h"),
        ("protocol__md", DOCUMENT + "| 0x62 | New |\n", "0x62", "op.h"),
        ("protocol__md", DOCUMENT.replace("0x20", "0x21"), "0x20", "protocol.md"),
    ],
)
def test_an_opcode_in_only_some_places_fails(
    tool, sources, capsys, name, text, value, absent
):
    # Arrange
    paths = sources(**{name: text})

    # Act
    result = tool.main(["--prefix", "OP_", *paths])

    # Assert
    output = capsys.readouterr().out
    line = next(row for row in output.splitlines() if row.startswith(value))
    assert result == 1
    assert absent in line.split("absent from", 1)[1]


def test_a_source_that_yields_no_opcode_fails(tool, sources, capsys):
    # Arrange
    paths = sources(op__h="int x;\n")

    # Act
    result = tool.main(["--prefix", "OP_", *paths])

    # Assert
    assert result == 2
    assert "op.h: no opcode found" in capsys.readouterr().out


def test_a_source_of_an_unknown_type_fails(tool, tmp_path, capsys):
    # Arrange
    path = tmp_path / "ops.xyz"
    path.write_text("0x10\n", encoding="utf-8")

    # Act
    result = tool.main(["--prefix", "OP_", str(path), str(path)])

    # Assert
    assert result == 2
    assert "unknown source type" in capsys.readouterr().out


def test_values_can_be_ignored(tool, sources):
    # Arrange
    paths = sources(decoder__sv=RTL)

    # Act
    result = tool.main(["--prefix", "OP_", "--ignore", "0xFF", *paths])

    # Assert
    assert result == 0


def test_one_source_is_not_a_comparison(tool, sources):
    # Arrange
    paths = sources()[:1]

    # Act
    with pytest.raises(SystemExit) as raised:
        tool.main(["--prefix", "OP_", *paths])

    # Assert
    assert raised.value.code == 2


def test_the_command_line_exits_with_the_result(sources):
    # Arrange
    arguments = ["--prefix", "OP_", *sources()]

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
    assert result.returncode == 0
    assert "agree" in result.stdout
