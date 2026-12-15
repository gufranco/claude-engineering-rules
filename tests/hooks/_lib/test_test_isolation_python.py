from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.test_isolation_python import py_test_level  # noqa: E402


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("def test_pays():\n    with lock:\n        time.sleep(1)\n", True),
        (
            "class TestPay:\n    async def test_pays(self):\n        await asyncio.sleep(1)\n",
            True,
        ),
        ("def test_pays():\n    for _ in range(3):\n        time.sleep(1)\n", False),
        ("class Helper:\n    time.sleep(1)\n", False),
        ("def test_pays():\n    start()\n\n    time.sleep(1)\n", True),
        ("time.sleep(1)\n", False),
    ],
)
def test_py_test_level_finds_the_enclosing_test_function(
    source: str, expected: bool
) -> None:
    # Arrange
    lines = source.split("\n")

    # Act
    inside = py_test_level(lines, len(lines) - 2)

    # Assert
    assert inside is expected
