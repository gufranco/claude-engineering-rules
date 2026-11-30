from __future__ import annotations

import re
from enum import Enum
from typing import Final


class ActionKind(str, Enum):
    PASSIVE = "passive"
    CONTACT = "contact"
    WRITE = "write"
    FORBIDDEN = "forbidden"


HELP_FLAGS: Final = frozenset({"--help", "-h", "--version"})

ESPTOOL_VERBS: Final = {
    "version": ActionKind.PASSIVE,
    "image-info": ActionKind.PASSIVE,
    "elf2image": ActionKind.PASSIVE,
    "make-image": ActionKind.PASSIVE,
    "merge-bin": ActionKind.PASSIVE,
    "erase-flash": ActionKind.FORBIDDEN,
    "write-flash": ActionKind.WRITE,
    "load-ram": ActionKind.WRITE,
}
ESPTOOL_ERASE_ALL: Final = frozenset({"--erase-all", "-e"})

FUSE_WRITE: Final = re.compile(
    r"burn-.*|write-protect-efuse|read-protect-efuse|set-flash-voltage|execute-scripts"
)
IDF_FUSE_WRITE: Final = re.compile(
    r"efuse-(?:burn.*|write-protect.*|read-protect.*|set-flash-voltage)"
)
IDF_BUILD_FUSE_TARGETS: Final = frozenset({"efuse-common-table", "efuse-custom-table"})
IDF_WRITES: Final = frozenset(
    {
        "flash",
        "app-flash",
        "bootloader-flash",
        "partition-table-flash",
        "encrypted-flash",
        "encrypted-app-flash",
        "dfu-flash",
    }
)
IDF_CONTACTS: Final = frozenset(
    {
        "monitor",
        "erase-otadata",
        "read-otadata",
        "openocd",
        "gdb",
        "gdbgui",
        "gdbtui",
        "coredump-info",
        "coredump-debug",
    }
)
PARTITION_WRITES: Final = frozenset({"write-partition", "write-ota-partition"})

FPGA_LOADER_PASSIVE: Final = frozenset(
    {"--list-boards", "--list-cables", "--list-fpga", "--scan-usb", "-V", "--Version"}
)
FPGA_LOADER_ERASE: Final = "--bulk-erase"
EFINITY_FLOW_FLAGS: Final = frozenset({"-f", "--flow"})
EFINITY_PROGRAM_FLOW: Final = "program"

OPENOCD_ERASE: Final = re.compile(r"mass_erase|flash\s+erase|erase_sector")
OPENOCD_WRITE: Final = re.compile(r"\bprogram\s|write_image|write_bank")

GENERIC_PROGRAMMERS: Final = frozenset(
    {
        "JFlashExe",
        "JLinkExe",
        "avrdude",
        "bossac",
        "dfu-util",
        "ecpprog",
        "flashrom",
        "fujprog",
        "iceprog",
        "minipro",
        "nrfjprog",
        "picotool",
        "probe-rs",
        "pyocd",
        "quartus_pgm",
        "st-flash",
        "stm32flash",
        "xc3sprog",
    }
)
ARTIFACT_WRITERS: Final = frozenset({"ftdi_program"})
GENERIC_ERASE: Final = re.compile(
    r"-{0,2}(?:bulk|chip|mass|full)?[-_]?erase(?:[-_]?(?:all|chip|flash))?"
)
FUSE_MEMORY_WRITE: Final = re.compile(r"(?:[lhe]?fuse\d?|lock):w:.*")

NAKED_VERBS: Final = {
    "erase-flash": ActionKind.FORBIDDEN,
    "burn-key": ActionKind.FORBIDDEN,
    "burn-key-digest": ActionKind.FORBIDDEN,
    "burn-efuse": ActionKind.FORBIDDEN,
    "burn-bit": ActionKind.FORBIDDEN,
    "burn-block-data": ActionKind.FORBIDDEN,
    "write-protect-efuse": ActionKind.FORBIDDEN,
    "read-protect-efuse": ActionKind.FORBIDDEN,
    "write-flash": ActionKind.WRITE,
}

SCRIPT_WRITE_VERBS: Final = re.compile(
    r"(?:flash|program|prog|burn|write|upload|ota|update)(?:[-_].*)?"
)
SCRIPT_ERASE_VERBS: Final = re.compile(r"(?:erase|wipe)(?:[-_].*)?")
MAKE_WRITE_TARGETS: Final = re.compile(r"(?:flash|program|prog|upload|burn)(?:[-_].*)?")

INERT_HEADS: Final = frozenset(
    {
        "apt",
        "apt-get",
        "brew",
        "case",
        "dnf",
        "echo",
        "export",
        "fd",
        "file",
        "find",
        "for",
        "fuser",
        "gh",
        "git",
        "grep",
        "ls",
        "lsof",
        "man",
        "pip",
        "pip3",
        "pipx",
        "printf",
        "readlink",
        "realpath",
        "rg",
        "select",
        "stat",
        "test",
        "[",
        "[[",
        "type",
        "udevadm",
        "which",
    }
)
EXEC_FLAGS: Final = frozenset(
    {"-exec", "-execdir", "-ok", "-okdir", "-x", "-X", "--exec", "--exec-batch"}
)
FINDERS: Final = frozenset({"find", "fd"})
INERT_UV_VERBS: Final = frozenset({"tool", "pip", "add", "sync", "lock"})
SHELL_KEYWORDS: Final = frozenset(
    {"if", "elif", "while", "until", "then", "else", "do", "!", "time"}
)
SERIAL_DEVICE: Final = re.compile(
    r"/dev/(?:ttyUSB|ttyACM|ttyS|cu\.|tty\.usb|serial/)\S*"
)
TOOL_MENTION: Final = re.compile(
    r"\b(?:esptool|espefuse|idf\.py|openFPGALoader|efx_run|ftdi_program|openocd"
    r"|iceprog|flashrom|avrdude|dfu-util|picotool|probe-rs|pyocd|st-flash)\b"
    r"|serial\.Serial\("
)
WRAPPERS: Final[dict[str, frozenset[str]]] = {
    "caffeinate": frozenset({"-t", "-w"}),
    "command": frozenset(),
    "doas": frozenset({"-u", "-C"}),
    "env": frozenset({"-u", "-C"}),
    "exec": frozenset({"-a"}),
    "nice": frozenset({"-n"}),
    "nohup": frozenset(),
    "stdbuf": frozenset({"-i", "-o", "-e"}),
    "sudo": frozenset({"-u", "-g", "-C", "-h", "-p"}),
    "time": frozenset(),
    "timeout": frozenset({"-s", "-k"}),
    "xargs": frozenset({"-I", "-L", "-n", "-P", "-d"}),
}
WRAPPER_OPERAND: Final = re.compile(r"-.*|\d+(?:\.\d+)?[smhd]?|[A-Za-z_]\w*=.*")
TEXT_INTERPRETERS: Final = frozenset(
    {
        "expect",
        "lua",
        "node",
        "osascript",
        "perl",
        "php",
        "ruby",
        "tclsh",
    }
)
TEXT_SUFFIXES: Final = (".exp", ".js", ".lua", ".mjs", ".php", ".pl", ".rb", ".tcl")
PYTHON_VALUE_FLAGS: Final = frozenset({"-W", "-X"})
ARTIFACT_SUFFIXES: Final = (
    ".bin",
    ".bit",
    ".dfu",
    ".elf",
    ".fs",
    ".hex",
    ".img",
    ".jed",
    ".mcs",
    ".pof",
    ".rbf",
    ".sof",
    ".svf",
    ".uf2",
)
PORT_FLAGS: Final = frozenset({"-p", "--port", "--serial"})
PORT_VARIABLES: Final = ("ESP_PORT", "ESPPORT", "ESPTOOL_PORT")
