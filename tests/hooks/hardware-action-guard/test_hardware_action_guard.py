from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from _helpers.hook_assertions import HookResult, assert_allowed, assert_blocked
from faker import Faker

HOOK = "hardware-action-guard"
PROFILE_ENV = "CLAUDE_HARDWARE_PROFILE"
IMAGE = "fpga/outflow/CORE.hex"
APP = "firmware/build/app.bin"

GATED_SCRIPT = """#!/usr/bin/env bash
case "$2" in --ack) esptool.py write_flash 0x0 app.bin ;; esac
"""
PLAIN_FLASHER = """#!/usr/bin/env bash
set -e
esptool.py --port "$PORT" erase_flash
"""
CHECK_SCRIPT = """#!/usr/bin/env bash
command -v esptool.py >/dev/null
"""


def _write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def board(tmp_path: Path, faker: Faker) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=30)
    _write(tmp_path, "fpga/top.sv", "module top; endmodule\n")
    _write(tmp_path, IMAGE, faker.sentence())
    _write(tmp_path, APP, faker.sentence())
    _write(tmp_path, "scripts/logic.sh", GATED_SCRIPT)
    _write(tmp_path, "scripts/radio.sh", GATED_SCRIPT)
    _write(tmp_path, "scripts/doctor.sh", CHECK_SCRIPT)
    _write(tmp_path, "scripts/wipe.sh", PLAIN_FLASHER)
    _write(
        tmp_path,
        "profile.json",
        json.dumps(
            {
                "scripts": [
                    {
                        "script": "*/scripts/logic.sh",
                        "verb": "program",
                        "kind": "write",
                        "artifacts": [IMAGE],
                        "device": "FT2232H",
                    },
                    {
                        "script": "*/scripts/radio.sh",
                        "verb": "flash",
                        "kind": "write",
                        "artifacts": [APP],
                    },
                ]
            }
        ),
    )
    return tmp_path


@pytest.fixture
def guard(tool_use, run_hook, board):
    def _run(command: str, **env: str) -> HookResult:
        payload = tool_use("Bash", {"command": command}, cwd=str(board))
        defaults = {PROFILE_ENV: str(board / "profile.json")}
        return run_hook(HOOK, payload, env={**defaults, **env})

    return _run


def _decision(result: HookResult) -> dict[str, str]:
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert isinstance(output, dict)
    return output


def _assert_asks(result: HookResult) -> str:
    assert result.code == 0, result.stderr
    decision = _decision(result)
    assert decision["permissionDecision"] == "ask"
    return decision["permissionDecisionReason"]


def test_programming_shows_device_artifact_size_and_digest(guard, board):
    # Arrange
    data = (board / IMAGE).read_bytes()

    # Act
    result = guard("./scripts/logic.sh program --ack ready")

    # Assert
    reason = _assert_asks(result)
    assert "device: FT2232H" in reason
    assert f"{board / IMAGE}" in reason
    assert f"{len(data)} bytes" in reason
    assert hashlib.sha256(data).hexdigest() in reason


@pytest.mark.parametrize(
    "command",
    [
        "./scripts/radio.sh flash --ack ready",
        "USE_SUDO=1 ALLOW_DIRTY=1 ./scripts/logic.sh program --ack proceed",
        "bash scripts/logic.sh program --ack=ready",
        "./scripts/radio.sh id --ack ready",
        "./scripts/radio.sh ota firmware/build/app.bin --ack ready",
        "esptool.py -p /dev/ttyUSB0 write_flash 0x0 firmware/build/app.bin",
        "esptool --port /dev/cu.usbserial write-flash 0x0 firmware/build/app.bin",
        '"$PY" -m esptool --chip esp32 chip_id',
        "python3 -m esptool flash_id",
        "sudo -n esptool.py read_flash 0 4096 out.img",
        "cd firmware && esptool.py write_flash 0x0 build/app.bin",
        "(cd firmware && esptool.py write_flash 0x0 build/app.bin)",
        "bash -c 'esptool.py write_flash 0x0 firmware/build/app.bin'",
        "ssh lab 'esptool.py chip_id'",
        "eval 'esptool.py chip_id'",
        "echo $(esptool.py chip_id)",
        "echo `esptool.py chip_id`",
        "$(command -v esptool.py) chip_id",
        "PORT=$(cat port) esptool.py chip_id",
        "T=esptool.py; $T chip_id",
        "espefuse.py summary",
        "idf.py monitor",
        "idf.py -p /dev/ttyUSB0 erase-otadata",
        "idf.py efuse-summary",
        "parttool.py get_partition_info --partition-name nvs",
        "otatool.py switch_ota_partition --slot 0",
        "openFPGALoader -f fpga/outflow/CORE.hex",
        "openFPGALoader --detect",
        "openocd -f board.cfg -c 'program firmware/build/app.bin verify'",
        "openocd -f board.cfg",
        "iceprog fpga/outflow/CORE.hex",
        "flashrom -p serprog -r dump.img",
        "avrdude -U flash:w:firmware/build/app.bin:r -V",
        "picocom /dev/ttyUSB0",
        "cat /dev/ttyACM0",
        "python3 tools/ota.py firmware/build/app.bin -p /dev/ttyUSB0",
        "python3 -c 'import serial; serial.Serial(\"COM3\")'",
        "python3 - <<'EOF'\nimport esptool\nesptool.main([])\nEOF",
        "bash <<'EOF'\nesptool.py chip_id\nEOF",
        "esptool.py write_flash @args.txt firmware/build/app.bin",
        "if ! esptool.py chip_id; then echo no; fi",
        "./vendor/unknown_tool write_flash 0x0 firmware/build/app.bin",
    ],
)
def test_a_hardware_command_asks_the_operator(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    _assert_asks(result)


@pytest.mark.parametrize(
    "command",
    [
        "./scripts/radio.sh erase --ack ready --i-understand-erase",
        "esptool.py --chip esp32 erase_flash",
        "esptool erase-flash",
        "esptool.py write_flash --erase-all 0x0 firmware/build/app.bin",
        "esptool.py write_flash -e 0x0 firmware/build/app.bin",
        "espefuse.py --port /dev/ttyUSB0 burn_key secure_boot_v2 key.pem",
        "espefuse burn-efuse WDT_DELAY_SEL 1",
        "espefuse.py write_protect_efuse WR_DIS",
        "espefuse.py set_flash_voltage 3.3V",
        "idf.py erase-flash",
        "idf.py -p /dev/ttyUSB0 erase_flash flash",
        "idf.py efuse-burn KEY 1",
        "openFPGALoader --bulk-erase",
        "openocd -c 'mass_erase 0'",
        "pyocd erase --chip",
        "avrdude -U lfuse:w:0xff:m",
        "./scripts/wipe.sh",
        "bash scripts/wipe.sh",
        "./vendor/unknown_tool burn_key BLOCK1 key.bin",
        "make erase-flash",
        "find . -name x -exec esptool.py erase_flash ;",
        "cat > new.sh <<'EOF'\nesptool.py erase_flash\nEOF\nbash new.sh",
    ],
)
def test_a_fuse_write_or_full_erase_is_denied_with_a_line_for_the_user(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    assert_blocked(result, f"! {request}")


@pytest.mark.parametrize(
    "command",
    [
        "./scripts/logic.sh preflight",
        "./scripts/radio.sh detect",
        "ESP_PORT=/dev/ttyUSB0 ./scripts/radio.sh preflight",
        "./scripts/radio.sh monitor 5",
        "./scripts/doctor.sh",
        "./scripts/missing.sh --ack ready",
        "idf.py build",
        "idf.py --help flash",
        "idf.py efuse-common-table",
        "esptool.py version",
        "esptool.py image_info firmware/build/app.bin",
        "esptool.py --help",
        "esptool.py",
        "espefuse.py --virt burn_key BLOCK1 key.bin",
        "openFPGALoader --list-boards",
        "openFPGALoader -V",
        "find . -name esptool.py",
        "openFPGALoader",
        "efx_run CORE --prj -f compile",
        "openocd --version",
        "flashrom --help",
        "flashrom",
        "brew install openocd picotool",
        "uv tool install esptool",
        "uv pip install esptool",
        "grep -rn esptool scripts",
        "git commit -m 'esptool.py erase_flash'",
        "git log -- esptool.py",
        "ls /dev/ttyUSB0",
        "for dev in /dev/ttyUSB*; do echo $dev; done",
        "if [ -e /dev/ttyUSB0 ]; then echo yes; fi",
        "command -v esptool.py",
        "cat > notes.txt <<'EOF'\nesptool.py erase_flash\nEOF",
        "python3 - <<'EOF'\nprint(1)\nEOF",
        "python3 -c 'print(1)'",
        "echo 'unterminated",
        "make test",
        "make",
        "cd",
        "export ESP_PORT=/dev/ttyUSB0",
        "",
    ],
)
def test_a_passive_command_runs_with_no_prompt(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    assert_allowed(result)
    assert result.stdout == ""


@pytest.mark.parametrize(
    "command",
    [
        "esptool.py write_flash 0x0 build/missing.bin",
        "idf.py -p /dev/ttyUSB0 flash monitor",
        "efx_run ABSENT --prj -f program",
        "./scripts/radio.sh program --ack ready",
        "parttool.py write_partition --partition-name nvs",
        "make flash",
        "make -C firmware program-board",
    ],
)
def test_a_write_whose_artifact_cannot_be_read_is_denied(guard, command):
    # Arrange
    request = command

    # Act
    result = guard(request)

    # Assert
    assert_blocked(result, "artifact")


def test_make_flash_runs_outside_a_hardware_repository(guard, board):
    # Arrange
    (board / "fpga/top.sv").unlink()

    # Act
    result = guard("make flash")

    # Assert
    assert_allowed(result)


def test_an_idf_flash_lists_every_file_the_build_writes(guard, board, faker):
    # Arrange
    boot = _write(board, "build/bootloader.bin", faker.sentence())
    flash_files = {"0x1000": "bootloader.bin"}
    _write(board, "build/flasher_args.json", json.dumps({"flash_files": flash_files}))

    # Act
    result = guard("idf.py -p /dev/ttyUSB0 flash monitor")

    # Assert
    reason = _assert_asks(result)
    assert hashlib.sha256(boot.read_bytes()).hexdigest() in reason
    assert "device: /dev/ttyUSB0" in reason


@pytest.mark.parametrize(
    ("command", "prefix"),
    [("idf.py -B out flash", "out"), ("idf.py -C app -B out flash", "app/out")],
)
def test_an_idf_flash_reads_the_named_build_directory(
    guard, board, faker, command, prefix
):
    # Arrange
    boot = _write(board, f"{prefix}/boot.bin", faker.sentence())
    flash_files = {"0x1000": "boot.bin"}
    _write(
        board, f"{prefix}/flasher_args.json", json.dumps({"flash_files": flash_files})
    )

    # Act
    result = guard(command)

    # Assert
    assert str(boot) in _assert_asks(result)


@pytest.mark.parametrize("text", ["not json", "[]", '{"flash_files": 3}'])
def test_an_idf_flash_with_unusable_metadata_is_denied(guard, board, text):
    # Arrange
    _write(board, "build/flasher_args.json", text)

    # Act
    result = guard("idf.py flash")

    # Assert
    assert_blocked(result, "artifact")


def test_an_efinity_program_flow_names_the_generated_image(guard, board):
    # Arrange
    command = "cd fpga && efx_run CORE --prj --flow=program"

    # Act
    result = guard(command)

    # Assert
    assert str(board / IMAGE) in _assert_asks(result)


def test_an_esptool_argument_file_is_expanded(guard, board, faker):
    # Arrange
    boot = _write(board, "boot.bin", faker.sentence())
    _write(board, "flash_args", "--flash_mode dio\n0x1000 boot.bin\n")

    # Act
    result = guard("esptool.py write_flash @flash_args")

    # Assert
    assert str(boot) in _assert_asks(result)


def test_an_unreadable_artifact_is_denied(guard, board):
    # Arrange
    (board / IMAGE).chmod(0)

    # Act
    result = guard("./scripts/logic.sh program --ack ready")

    # Assert
    assert_blocked(result, "artifact")


def test_an_unreadable_script_is_denied(guard, board):
    # Arrange
    (board / "scripts/radio.sh").chmod(0)

    # Act
    result = guard("./scripts/radio.sh detect")

    # Assert
    assert_blocked(result, "could not be read")


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"scripts": 3}',
        '{"scripts": [3]}',
        '{"scripts": [{"script": 1, "verb": "program"}]}',
        '{"scripts": [{"script": "*", "verb": "x", "kind": "maybe"}]}',
    ],
)
def test_a_malformed_profile_denies_a_gated_script(guard, board, text):
    # Arrange
    _write(board, "profile.json", text)

    # Act
    result = guard("./scripts/logic.sh program --ack ready")

    # Assert
    assert_blocked(result, "HardwareProfileError")


def test_a_missing_profile_denies_a_gated_write(guard, board):
    # Arrange
    missing = str(board / "absent.json")

    # Act
    result = guard("./scripts/logic.sh program --ack ready", **{PROFILE_ENV: missing})

    # Assert
    assert_blocked(result, "artifact")


def test_a_profile_may_forbid_a_verb(guard, board):
    # Arrange
    entry = {"script": "*/radio.sh", "verb": "unlock", "kind": "forbidden"}
    _write(board, "profile.json", json.dumps({"scripts": [entry]}))

    # Act
    result = guard("./scripts/radio.sh unlock --ack ready")

    # Assert
    assert_blocked(result, "! ./scripts/radio.sh unlock")


def test_a_forbidden_action_ignores_the_session_bypass_file(
    run_hook, tool_use, board, tmp_path_factory
):
    # Arrange
    state = tmp_path_factory.mktemp("bypass") / "state.json"
    state.write_text(
        json.dumps({"bypasses": [{"hook": "*", "expires_at": "2999-01-01T00:00:00Z"}]}),
        encoding="utf-8",
    )
    payload = tool_use("Bash", {"command": "esptool.py erase_flash"}, cwd=str(board))

    # Act
    result = run_hook(HOOK, payload, env={"CLAUDE_BYPASS_STATE": str(state)})

    # Assert
    assert_blocked(result, "erase_flash")


def test_the_operator_variable_switches_the_guard_off(guard):
    # Arrange
    command = "esptool.py erase_flash"

    # Act
    result = guard(command, HARDWARE_ACTION_GUARD_DISABLE="1")

    # Assert
    assert_allowed(result)


def test_another_tool_is_ignored(tool_use, run_hook):
    # Arrange
    payload = tool_use("Read", {"command": "esptool.py erase_flash"})

    # Act
    result = run_hook(HOOK, payload)

    # Assert
    assert_allowed(result)
