from __future__ import annotations

import importlib.util
import json
import os
import string
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from faker import Faker

from _helpers.cov_env import apply_coverage_env
from _helpers.raising import raising

CHECKER = Path(__file__).resolve().parents[2] / "tools" / "figure-check.py"
FRAME = b"0 0 0 RG 2 w 1 1 198 98 re S\n"
CENTERED_BOX = b"0 0 0 rg 80 30 40 40 re f"
FULL_PAGE_IMAGE = b"q 200 0 0 100 0 0 cm /Im1 Do Q"
CATALOG = b"<< /Type /Catalog /Pages 2 0 R >>"


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("figure_check", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["figure_check"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def checker() -> ModuleType:
    return load_checker()


def stream(data: bytes, extra: str = "") -> bytes:
    return (
        f"<< /Length {len(data)} {extra}>>\nstream\n".encode() + data + b"\nendstream"
    )


def pdf(objects: list[bytes]) -> bytes:
    out = b"%PDF-1.4\n"
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets = [*offsets, len(out)]
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    trailer = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
    return out + f"{trailer}startxref\n{xref}\n%%EOF\n".encode()


def page_object(resources: str) -> bytes:
    return (
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] "
        f"/Resources {resources} /Contents 4 0 R >>"
    ).encode()


def one_page(
    content: bytes, resources: str = "<< >>", extra: list[bytes] | None = None
) -> bytes:
    return pdf(
        [
            CATALOG,
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            page_object(resources),
            stream(content),
            *(extra or []),
        ]
    )


def two_pages() -> bytes:
    return pdf(
        [
            CATALOG,
            b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
            page_object("<< >>"),
            stream(FRAME),
            page_object("<< >>"),
        ]
    )


def text_content(size: int, word: str) -> bytes:
    return FRAME + f"BT /F1 {size} Tf 20 40 Td ({word}) Tj ET".encode()


def embedded_font(name: str) -> list[bytes]:
    return [
        (
            f"<< /Type /Font /Subtype /TrueType /BaseFont /{name} "
            "/FirstChar 32 /LastChar 126 /FontDescriptor 6 0 R >>"
        ).encode(),
        (
            f"<< /Type /FontDescriptor /FontName /{name} /Flags 32 "
            "/FontBBox [0 0 1000 1000] /ItalicAngle 0 /Ascent 900 /Descent -200 "
            "/CapHeight 700 /StemV 80 /FontFile2 7 0 R >>"
        ).encode(),
        stream(b"\x00\x01\x00\x00"),
    ]


def type3_font() -> list[bytes]:
    return [
        (
            "<< /Type /Font /Subtype /Type3 /FontBBox [0 0 1000 1000] "
            "/FontMatrix [0.001 0 0 0.001 0 0] /CharProcs << /a 6 0 R >> "
            "/Encoding << /Type /Encoding /Differences [72 /a] >> "
            "/FirstChar 72 /LastChar 72 /Widths [1000] /Resources << >> >>"
        ).encode(),
        stream(b"1000 0 0 0 1000 1000 d1 0 0 1000 1000 re f"),
    ]


def image_object() -> bytes:
    extra = "/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8 "
    return stream(b"\x00\xff\xff\x00", extra)


def subset_name(faker: Faker, family: str) -> str:
    return f"{faker.lexify('??????', letters=string.ascii_uppercase)}+{family}"


def word(faker: Faker) -> str:
    return faker.lexify("??????", letters=string.ascii_letters)


def write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def clean_figure(tmp_path: Path, faker: Faker) -> Path:
    data = one_page(
        text_content(12, word(faker)),
        "<< /Font << /F1 5 0 R >> >>",
        embedded_font(subset_name(faker, "Arial")),
    )
    return write(tmp_path / "clean.pdf", data)


def times_figure(tmp_path: Path, size: int, text: str) -> Path:
    data = one_page(
        text_content(size, text),
        "<< /Font << /F1 5 0 R >> >>",
        [b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>"],
    )
    return write(tmp_path / "times.pdf", data)


def raster_figure(tmp_path: Path) -> Path:
    data = one_page(
        FULL_PAGE_IMAGE, "<< /XObject << /Im1 5 0 R >> >>", [image_object()]
    )
    return write(tmp_path / "raster.pdf", data)


def findings(
    checker: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> tuple[int, list[tuple[str, str]]]:
    exit_code = checker.main([*argv, "--json"])
    rows = json.loads(capsys.readouterr().out)
    return exit_code, [(row["check"], row["detail"]) for row in rows]


def test_a_clean_vector_figure_exits_zero(checker, tmp_path, faker, capsys):
    # Arrange
    figure = clean_figure(tmp_path, faker)

    # Act
    exit_code = checker.main([str(figure)])

    # Assert
    assert exit_code == 0
    assert capsys.readouterr().out.strip() == "0 findings"


def test_a_raster_image_is_reported(checker, tmp_path, capsys):
    # Arrange
    figure = raster_figure(tmp_path)

    # Act
    result = findings(checker, capsys, [str(figure)])

    # Assert
    assert result == (1, [("raster", "page 1: 2x2 image")])


def test_allow_raster_accepts_an_image(checker, tmp_path):
    # Arrange
    figure = raster_figure(tmp_path)

    # Act
    exit_code = checker.main([str(figure), "--allow-raster"])

    # Assert
    assert exit_code == 0


def test_an_unembedded_serif_font_with_tiny_text_is_reported(
    checker, tmp_path, faker, capsys
):
    # Arrange
    text = word(faker)
    figure = times_figure(tmp_path, 3, text)

    # Act
    result = findings(checker, capsys, [str(figure)])

    # Assert
    assert result == (
        1,
        [
            ("font", "Times-Roman is not embedded"),
            ("font", "Times-Roman is a serif face; use Arial or Helvetica"),
            ("text", f"1 words below 6 pt at scale 1; smallest '{text}' at 2.7 pt"),
        ],
    )


def test_allow_font_exempts_the_serif_check_only(checker, tmp_path, faker, capsys):
    # Arrange
    figure = times_figure(tmp_path, 12, word(faker))

    # Act
    result = findings(checker, capsys, [str(figure), "--allow-font", "^times"])

    # Assert
    assert result == (1, [("font", "Times-Roman is not embedded")])


def test_a_type3_font_is_reported(checker, tmp_path, capsys):
    # Arrange
    data = one_page(text_content(12, "H"), "<< /Font << /F1 5 0 R >> >>", type3_font())
    figure = write(tmp_path / "type3.pdf", data)

    # Act
    exit_code, rows = findings(checker, capsys, [str(figure)])

    # Assert
    assert exit_code == 1
    assert rows == [("font", "[none] is a Type 3 font; set pdf.fonttype to 42")]


def test_text_is_measured_at_the_final_scale(checker, tmp_path, faker, capsys):
    # Arrange
    figure = clean_figure(tmp_path, faker)

    # Act
    exit_code, rows = findings(checker, capsys, [str(figure), "--scale", "0.4"])

    # Assert
    assert exit_code == 1
    assert [check for check, _ in rows] == ["text"]
    assert rows[0][1].endswith("at 5.3 pt")


def test_loose_margins_are_reported_per_side(checker, tmp_path, capsys):
    # Arrange
    figure = write(tmp_path / "box.pdf", one_page(CENTERED_BOX))

    # Act
    result = findings(checker, capsys, [str(figure)])

    # Assert
    assert result == (
        1,
        [
            ("margin", "left margin 80.0 pt; limit 4 pt"),
            ("margin", "top margin 30.0 pt; limit 4 pt"),
            ("margin", "right margin 80.0 pt; limit 4 pt"),
            ("margin", "bottom margin 30.0 pt; limit 4 pt"),
        ],
    )


def test_a_wider_margin_limit_accepts_the_box(checker, tmp_path):
    # Arrange
    figure = write(tmp_path / "box.pdf", one_page(CENTERED_BOX))

    # Act
    exit_code = checker.main([str(figure), "--max-margin-pt", "90"])

    # Assert
    assert exit_code == 0


def test_a_blank_page_is_reported(checker, tmp_path, capsys):
    # Arrange
    figure = write(tmp_path / "blank.pdf", one_page(b""))

    # Act
    result = findings(checker, capsys, [str(figure)])

    # Assert
    assert result == (1, [("blank", "page 1 has no ink")])


def test_a_two_page_file_is_reported(checker, tmp_path, capsys):
    # Arrange
    figure = write(tmp_path / "two.pdf", two_pages())

    # Act
    result = findings(checker, capsys, [str(figure)])

    # Assert
    assert result == (1, [("pages", "2 pages; a figure file holds one")])


def test_every_path_is_checked(checker, tmp_path, faker, capsys):
    # Arrange
    clean = clean_figure(tmp_path, faker)
    raster = raster_figure(tmp_path)

    # Act
    exit_code = checker.main([str(clean), str(raster)])

    # Assert
    out = capsys.readouterr().out
    assert exit_code == 1
    assert out == f"{raster}: raster page 1: 2x2 image\n1 findings\n"


def test_a_missing_file_exits_two(checker, tmp_path, capsys):
    # Arrange
    missing = tmp_path / "absent.pdf"

    # Act
    exit_code = checker.main([str(missing)])

    # Assert
    assert exit_code == 2
    assert capsys.readouterr().err == f"figure-check: no such file: {missing}\n"


def test_a_file_that_is_not_a_pdf_exits_two(checker, tmp_path, faker, capsys):
    # Arrange
    figure = write(tmp_path / "fake.pdf", faker.text().encode())

    # Act
    exit_code = checker.main([str(figure)])

    # Assert
    assert exit_code == 2
    assert capsys.readouterr().err.startswith("figure-check: pdfinfo failed:")


def test_missing_poppler_exits_two(checker, tmp_path, faker, monkeypatch, capsys):
    # Arrange
    figure = clean_figure(tmp_path, faker)
    monkeypatch.setenv("PATH", str(tmp_path))

    # Act
    exit_code = checker.main([str(figure)])

    # Assert
    assert exit_code == 2
    assert "pdfinfo could not run" in capsys.readouterr().err


def test_a_poppler_timeout_exits_two(checker, tmp_path, faker, monkeypatch, capsys):
    # Arrange
    figure = clean_figure(tmp_path, faker)
    timeout = subprocess.TimeoutExpired("pdfinfo", checker.POPPLER_TIMEOUT_S)
    monkeypatch.setattr(checker.subprocess, "run", raising(timeout))

    # Act
    exit_code = checker.main([str(figure)])

    # Assert
    assert exit_code == 2
    assert "pdfinfo could not run" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--scale", "0"], "0 is not above zero"),
        (["--allow-font", "("], "bad pattern '('"),
    ],
)
def test_bad_options_exit_two(checker, tmp_path, faker, capsys, argv, message):
    # Arrange
    figure = clean_figure(tmp_path, faker)

    # Act
    attempt = lambda: checker.main([str(figure), *argv])  # noqa: E731

    # Assert
    with pytest.raises(SystemExit) as raised:
        attempt()
    assert raised.value.code == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"P6 2 2 255\n", "pdftoppm returned no greyscale page"),
        (b"P5 2 2 255\n\x00", "pdftoppm returned a truncated page"),
    ],
)
def test_unexpected_raster_output_raises(checker, data, message):
    # Arrange
    page = data

    # Act
    attempt = lambda: checker.parse_pgm(page)  # noqa: E731

    # Assert
    with pytest.raises(checker.CheckError, match=message):
        attempt()


@pytest.mark.parametrize(
    ("function", "argument", "message"),
    [
        ("table_body", "", "unexpected poppler table"),
        ("page_count", "Title: x", "pdfinfo reported no page count"),
    ],
)
def test_unexpected_poppler_text_raises(checker, function, argument, message):
    # Arrange
    parse = getattr(checker, function)

    # Act
    attempt = lambda: parse(argument)  # noqa: E731

    # Assert
    with pytest.raises(checker.CheckError, match=message):
        attempt()


@pytest.mark.parametrize(
    ("name", "serif"),
    [
        ("Times-Roman", True),
        ("DejaVuSerif", True),
        ("MicrosoftSansSerif", False),
        ("CMR10", True),
        ("Arial-BoldMT", False),
    ],
)
def test_serif_names_are_recognized(checker, name, serif):
    # Arrange
    font = name

    # Act
    result = checker.is_serif(font)

    # Assert
    assert result is serif


def test_the_script_runs_as_a_command(tmp_path):
    # Arrange
    figure = write(tmp_path / "box.pdf", one_page(CENTERED_BOX))

    # Act
    proc = subprocess.run(
        [sys.executable, str(CHECKER), str(figure)],
        capture_output=True,
        text=True,
        env=apply_coverage_env(dict(os.environ)),
        check=False,
    )

    # Assert
    assert (proc.returncode, proc.stderr) == (1, "")
