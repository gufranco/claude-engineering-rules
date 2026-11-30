from __future__ import annotations

import re
from pathlib import Path
from typing import Final

IMAGE_SUFFIXES: Final = (
    ".coe",
    ".hex",
    ".ihex",
    ".mem",
    ".mif",
    ".mot",
    ".s19",
    ".s28",
    ".s37",
    ".srec",
)
MAX_IMAGE_BYTES: Final = 2 << 20
UNREADABLE: Final = "the image could not be read, so it was not checked"
COMMENT: Final = re.compile(r"/\*.*?\*/|//[^\n]*|--[^\n]*", re.DOTALL)
ADDRESS: Final = re.compile(r"@[0-9a-fA-F]+")
HEX_WORD: Final = re.compile(r"\b[0-9a-fA-F]+\b")
INTEL_RECORD: Final = re.compile(r"^:([0-9a-fA-F]{10,})\s*$", re.MULTILINE)
MOTOROLA_RECORD: Final = re.compile(r"^S([123])([0-9a-fA-F]{6,})\s*$", re.MULTILINE)
MOTOROLA_ADDRESS_DIGITS: Final = {"1": 4, "2": 6, "3": 8}
NOTICE: Final = re.compile(
    rb"copyright|\(c\) ?[A-Z0-9]|all rights reserved|under license|licensed by",
    re.IGNORECASE,
)
PRINTABLE_RUN: Final = re.compile(rb"[\x20-\x7e]{4,}")
NOTICE_EXCERPT: Final = 60
SWAP_WIDTHS: Final = (1, 2, 4)


def _word_bytes(word: str) -> bytes:
    return bytes.fromhex(word if len(word) % 2 == 0 else f"0{word}")


def _intel(text: str) -> bytes:
    records = (match.group(1) for match in INTEL_RECORD.finditer(text))
    data = [record[8:-2] for record in records if record[6:8] == "00"]
    return b"".join(_word_bytes(part) for part in data)


def _motorola(text: str) -> bytes:
    found = MOTOROLA_RECORD.finditer(text)
    return b"".join(
        _word_bytes(match.group(2)[2 + MOTOROLA_ADDRESS_DIGITS[match.group(1)] : -2])
        for match in found
    )


def decoded_image(text: str) -> bytes:
    records = _intel(text) or _motorola(text)
    if records:
        return records
    plain = ADDRESS.sub(" ", COMMENT.sub(" ", text))
    return b"".join(_word_bytes(word) for word in HEX_WORD.findall(plain))


def _swapped(data: bytes, width: int) -> bytes:
    if width == 1:
        return data
    return b"".join(
        data[start : start + width][::-1] for start in range(0, len(data), width)
    )


def _notice_in(data: bytes) -> str | None:
    for run in PRINTABLE_RUN.finditer(data):
        match = NOTICE.search(run.group())
        if match:
            shown = run.group()[match.start() : match.start() + NOTICE_EXCERPT]
            return shown.decode("ascii").strip()
    return None


def vendor_notice(path: Path) -> str | None:
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        return None
    try:
        text = path.read_bytes()[:MAX_IMAGE_BYTES].decode("ascii", "replace")
    except OSError:
        return UNREADABLE
    data = decoded_image(text)
    found = (_notice_in(_swapped(data, width)) for width in SWAP_WIDTHS)
    return next((notice for notice in found if notice), None)
