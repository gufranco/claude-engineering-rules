from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.image_text import decoded_image, vendor_notice  # noqa: E402

NOTICE = b"\x00\x01Copyright ACME ENTERPRISES,LTD. 1994\x00\xff\xff"


def _words(data: bytes, width: int) -> str:
    padded = data + b"\0" * (-len(data) % width)
    chunks = [padded[i : i + width].hex() for i in range(0, len(padded), width)]
    return "@00000000 " + " ".join(chunks) + "\n"


def _intel(data: bytes) -> str:
    lines = [
        f":{len(data[i : i + 16]):02X}{i:04X}00{data[i : i + 16].hex()}00"
        for i in range(0, len(data), 16)
    ]
    return "\n".join([*lines, ":00000001FF"]) + "\n"


def _srec(data: bytes) -> str:
    lines = [
        f"S1{len(data[i : i + 16]) + 3:02X}{i:04X}{data[i : i + 16].hex()}00"
        for i in range(0, len(data), 16)
    ]
    return "\n".join(["S0030000FC", *lines, "S9030000FC"]) + "\n"


def _swapped(data: bytes, width: int) -> bytes:
    padded = data + b"\0" * (-len(data) % width)
    return b"".join(padded[i : i + width][::-1] for i in range(0, len(padded), width))


@pytest.mark.parametrize(
    "text",
    [
        _words(NOTICE, 1),
        _words(NOTICE, 2),
        _words(NOTICE, 4),
        "/* tool */\n// note\n" + _words(NOTICE, 2),
        _words(_swapped(NOTICE, 2), 2),
        _words(_swapped(NOTICE, 4), 4),
        _intel(NOTICE),
        _srec(NOTICE),
        "\n".join(f"{byte:02x}" for byte in NOTICE),
    ],
)
def test_a_vendor_notice_is_found_in_every_encoding(tmp_path, text):
    # Arrange
    path = tmp_path / "boot.mem"
    path.write_text(text, encoding="utf-8")

    # Act
    found = vendor_notice(path)

    # Assert
    assert found is not None
    assert "ACME ENTERPRISES" in found


@pytest.mark.parametrize(
    "data",
    [
        b"PRODUCED BY OR UNDER LICENSE FROM ACME",
        b"(C) ACME 1991.APR",
        b"ALL RIGHTS RESERVED",
    ],
)
def test_other_notices_are_found(tmp_path, data):
    # Arrange
    path = tmp_path / "boot.hex"
    path.write_text(_words(data, 1), encoding="utf-8")

    # Act
    found = vendor_notice(path)

    # Assert
    assert found is not None


@pytest.mark.parametrize(
    "text",
    [
        _words(b"plain coefficients 0123456789", 1),
        "00\n01\n02\n",
        "not hexadecimal at all\n",
        ":zz\n",
        "",
    ],
)
def test_an_image_without_a_notice_is_quiet(tmp_path, text):
    # Arrange
    path = tmp_path / "table.mem"
    path.write_text(text, encoding="utf-8")

    # Act
    found = vendor_notice(path)

    # Assert
    assert found is None


def test_a_file_of_another_type_is_not_decoded(tmp_path):
    # Arrange
    path = tmp_path / "boot.txt"
    path.write_text(_words(NOTICE, 1), encoding="utf-8")

    # Act
    found = vendor_notice(path)

    # Assert
    assert found is None


def test_an_image_that_cannot_be_read_is_reported(tmp_path):
    # Arrange
    path = tmp_path / "boot.mem"
    path.write_text(_words(NOTICE, 1), encoding="utf-8")
    path.chmod(0)

    # Act
    found = vendor_notice(path)

    # Assert
    assert found == "the image could not be read, so it was not checked"


def test_an_odd_number_of_digits_is_padded():
    # Arrange
    text = "@0 4 41 142\n"

    # Act
    data = decoded_image(text)

    # Assert
    assert data == b"\x04\x41\x01\x42"
