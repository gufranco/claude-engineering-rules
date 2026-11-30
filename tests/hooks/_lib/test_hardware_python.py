from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.hardware_actions import (  # noqa: E402
    ScriptUnreadableError,
    hardware_actions,
    severity,
)
from _lib.hardware_profile import PROFILE_ENV  # noqa: E402
from _lib.hardware_tools import ActionKind  # noqa: E402


@pytest.fixture(autouse=True)
def no_profile(monkeypatch, tmp_path):
    monkeypatch.setenv(PROFILE_ENV, str(tmp_path / "absent.json"))


def _worst(command: str, cwd: Path) -> ActionKind | None:
    found = hardware_actions(command, str(cwd))
    return max(found, key=severity).kind if found else None


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("import esptool\nesptool.main(['erase_flash'])\n", ActionKind.FORBIDDEN),
        ("import esptool as e\ne.main(args)\n", ActionKind.CONTACT),
        ("from esptool import main\nmain(['write_flash', '0'])\n", ActionKind.WRITE),
        ("from esptool import main as go\ngo(*args)\n", ActionKind.CONTACT),
        ("import esptool.cmds\nesptool.cmds.erase_flash(e)\n", ActionKind.FORBIDDEN),
        ("from esptool.cmds import detect_chip\ndetect_chip()\n", ActionKind.CONTACT),
        ("import espefuse\nespefuse.main(['burn_key', 'X'])\n", ActionKind.FORBIDDEN),
        ("import serial\nserial.Serial(find_port())\n", ActionKind.CONTACT),
        ("from serial import Serial as S\nS('COM3')\n", ActionKind.CONTACT),
        ("from pyftdi.spi import SpiController\nSpiController()\n", ActionKind.CONTACT),
        ("__import__('esptool').main(a)\n", ActionKind.CONTACT),
        (
            "import importlib\nm = importlib.import_module('esptool')\n",
            ActionKind.CONTACT,
        ),
        ("import runpy\nrunpy.run_module('espefuse')\n", ActionKind.CONTACT),
        ("import os\nos.system('esptool.py erase_flash')\n", ActionKind.FORBIDDEN),
        (
            "import os\nos.system(f'esptool.py -p {p} erase_flash')\n",
            ActionKind.FORBIDDEN,
        ),
        ("import os\nos.system('esptool.py ' + 'erase_flash')\n", ActionKind.FORBIDDEN),
        (
            "import os\nc = 'esptool.py erase_flash'\nos.system(c)\n",
            ActionKind.FORBIDDEN,
        ),
        (
            "import subprocess, sys\n"
            "subprocess.run([sys.executable, '-m', 'esptool', 'erase_flash'])\n",
            ActionKind.FORBIDDEN,
        ),
        (
            "import subprocess\ncmd = ['esptool.py', *port]\n"
            "cmd += ['erase_flash']\nsubprocess.run(cmd)\n",
            ActionKind.FORBIDDEN,
        ),
        (
            "import subprocess\nsubprocess.run(BASE + ['burn_key', 'BLOCK1'])\n",
            ActionKind.FORBIDDEN,
        ),
        (
            "import shlex, subprocess\n"
            "subprocess.run(shlex.split('openFPGALoader --bulk-erase'))\n",
            ActionKind.FORBIDDEN,
        ),
        (
            "import os\nos.execlp('esptool.py', 'esptool.py', 'erase_flash')\n",
            ActionKind.FORBIDDEN,
        ),
        (
            "from subprocess import run as go\ngo('idf.py flash', shell=True)\n",
            ActionKind.WRITE,
        ),
    ],
)
@pytest.mark.parametrize(
    "command",
    ["python3 tool.py", "./tool.py", "uv run tool.py", "sudo -n python3 -I tool.py"],
)
def test_a_python_script_is_read_for_what_it_runs(tmp_path, code, kind, command):
    # Arrange
    (tmp_path / "tool.py").write_text(code, encoding="utf-8")

    # Act
    worst = _worst(command, tmp_path)

    # Assert
    assert worst is kind


@pytest.mark.parametrize(
    "code",
    [
        "print('esptool.py erase_flash')\n",
        '"""Usage: esptool.py erase_flash"""\nimport subprocess\n',
        "import esptool\nprint(esptool.__version__)\n",
        "import serial.tools.list_ports\nserial.tools.list_ports.comports()\n",
        "import subprocess\nsubprocess.run(['git', 'status'])\n",
        "import subprocess\nsubprocess.run(command())\n",
        "TOOLS = ['esptool', 'erase_flash']\n",
        "import subprocess\nsubprocess.run(x)\nx = x\n",
        "import subprocess\nsubprocess.run()\n",
        "import subprocess\nsettings.path = 'x'\nlabel: str\n",
        "import importlib\nimportlib.import_module(name)\n",
    ],
)
def test_a_python_script_that_reaches_no_board_is_passive(tmp_path, code):
    # Arrange
    (tmp_path / "tool.py").write_text(code, encoding="utf-8")

    # Act
    worst = _worst("python3 tool.py", tmp_path)

    # Assert
    assert worst is None


@pytest.mark.parametrize(
    "command",
    [
        "python3 -c \"import esptool; esptool.main(['erase_flash'])\"",
        "python3 - <<'EOF'\nimport os\nos.system('esptool.py erase_flash')\nEOF",
        "cat > new.py <<'EOF'\nimport esptool\nesptool.main(['erase_flash'])\nEOF\n"
        "python3 new.py",
    ],
)
def test_inline_python_is_read_too(tmp_path, command):
    # Arrange
    cwd = tmp_path

    # Act
    worst = _worst(command, cwd)

    # Assert
    assert worst is ActionKind.FORBIDDEN


@pytest.mark.parametrize("entry", ["import flashlib", "from flashlib import go"])
def test_a_local_module_the_script_imports_is_read(tmp_path, entry):
    # Arrange
    library = "import esptool\ndef go():\n    esptool.main(['erase_flash'])\n"
    (tmp_path / "flashlib.py").write_text(library, encoding="utf-8")
    (tmp_path / "tool.py").write_text(f"{entry}\n", encoding="utf-8")

    # Act
    worst = _worst("python3 tool.py", tmp_path)

    # Assert
    assert worst is ActionKind.FORBIDDEN


def test_modules_that_import_each_other_are_read_once(tmp_path):
    # Arrange
    (tmp_path / "one.py").write_text("import two\n", encoding="utf-8")
    (tmp_path / "two.py").write_text("import one\n", encoding="utf-8")

    # Act
    worst = _worst("python3 one.py", tmp_path)

    # Assert
    assert worst is None


def test_a_module_run_by_name_is_read(tmp_path):
    # Arrange
    package = tmp_path / "bench"
    package.mkdir()
    code = "import esptool\nesptool.main(['erase_flash'])\n"
    (package / "__main__.py").write_text(code, encoding="utf-8")
    (package / "wipe.py").write_text(code, encoding="utf-8")

    # Act
    found = [_worst(f"python3 -m {name}", tmp_path) for name in ("bench", "bench.wipe")]

    # Assert
    assert found == [ActionKind.FORBIDDEN, ActionKind.FORBIDDEN]


def test_an_unknown_module_runs(tmp_path):
    # Arrange
    command = "python3 -m http.server"

    # Act
    worst = _worst(command, tmp_path)

    # Assert
    assert worst is None


def test_a_test_file_is_judged_on_its_direct_calls_only(tmp_path):
    # Arrange
    (tmp_path / "ota.py").write_text("import serial\nserial.Serial('x')\n")
    body = "import subprocess, ota\nCASES = ['esptool.py', 'erase_flash']\n"
    (tmp_path / "test_ota.py").write_text(body, encoding="utf-8")
    direct = "import esptool\nesptool.main(['erase_flash'])\n"
    (tmp_path / "test_wipe.py").write_text(direct, encoding="utf-8")

    # Act
    found = [_worst(f"python3 {n}", tmp_path) for n in ("test_ota.py", "test_wipe.py")]

    # Assert
    assert found == [None, ActionKind.FORBIDDEN]


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("print 'x'\nos.system('esptool erase_flash')\n", ActionKind.CONTACT),
        ("print 'x'\n", None),
    ],
)
def test_a_script_that_does_not_parse_is_judged_on_its_text(tmp_path, code, kind):
    # Arrange
    (tmp_path / "tool.py").write_text(code, encoding="utf-8")

    # Act
    worst = _worst("python3 tool.py", tmp_path)

    # Assert
    assert worst is kind


@pytest.mark.parametrize(
    ("name", "command"),
    [("tool.rb", "ruby tool.rb"), ("tool.js", "node tool.js"), ("tool", "./tool")],
)
def test_a_script_in_another_language_is_judged_on_its_text(tmp_path, name, command):
    # Arrange
    text = "#!/usr/bin/env ruby\nsystem('esptool.py erase_flash')\n"
    (tmp_path / name).write_text(text, encoding="utf-8")

    # Act
    worst = _worst(command, tmp_path)

    # Assert
    assert worst is ActionKind.CONTACT


def test_a_python_script_that_cannot_be_read_stops_the_command(tmp_path):
    # Arrange
    script = tmp_path / "tool.py"
    script.write_text("pass\n", encoding="utf-8")
    script.chmod(0)

    # Act
    with pytest.raises(ScriptUnreadableError) as raised:
        hardware_actions("python3 tool.py", str(tmp_path))

    # Assert
    assert str(script) in str(raised.value)


def test_the_command_line_supplies_the_artifact(tmp_path):
    # Arrange
    code = "import os\nos.system('idf.py flash')\n"
    (tmp_path / "tool.py").write_text(code, encoding="utf-8")

    # Act
    found = hardware_actions("python3 tool.py app.bin --port COM9", str(tmp_path))

    # Assert
    assert found[0].args[-3:] == ("app.bin", "--port", "COM9")


@pytest.mark.parametrize(
    ("listed", "kind"), [(True, None), (False, ActionKind.FORBIDDEN)]
)
def test_an_acknowledgement_flag_is_trusted_only_for_a_profiled_script(
    tmp_path, monkeypatch, listed, kind
):
    # Arrange
    script = "esptool.py erase_flash\n" + 'case "$1" in --ack) ;; esac\n'
    (tmp_path / "board.sh").write_text(script, encoding="utf-8")
    entry = {"script": "*/board.sh", "verb": "erase", "kind": "forbidden"}
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"scripts": [entry] if listed else []}))
    monkeypatch.setenv(PROFILE_ENV, str(profile))

    # Act
    worst = _worst("./board.sh detect", tmp_path)

    # Assert
    assert worst is kind
