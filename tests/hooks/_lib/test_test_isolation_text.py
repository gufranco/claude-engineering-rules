from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))

from _lib.test_isolation_text import Source, in_literal, last_argument, positive  # noqa: E402


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("1_500", "1500"), ("0.5", "0.5"), ("0", None), ("ms", None), ("2e3", None)],
)
def test_positive_reads_numeric_literals_above_zero(
    literal: str, expected: str | None
) -> None:
    # Arrange
    candidate = literal

    # Act
    shown = positive(candidate)

    # Assert
    assert shown == expected


def test_last_argument_skips_commas_inside_nested_calls() -> None:
    # Arrange
    text = "setTimeout(() => resolve(a, b), 250)"

    # Act
    argument = last_argument(text, text.index("("))

    # Assert
    assert argument == "250"


def test_in_literal_is_false_past_the_masked_text() -> None:
    # Arrange
    source = Source(path="/repo/a.test.ts", raw="x;\n", masked="x;")

    # Act
    inside = in_literal(source, 2)

    # Assert
    assert inside is False
