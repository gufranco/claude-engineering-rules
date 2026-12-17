#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

POPPLER_TIMEOUT_S = 60.0
RENDER_DPI = 144
POINTS_PER_INCH = 72
PIXEL_PT = POINTS_PER_INCH / RENDER_DPI
INK_BELOW = 250
DEFAULT_MIN_TEXT_PT = 6.0
DEFAULT_MAX_MARGIN_PT = 4.0
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2
INK_TABLE = bytes(1 if value < INK_BELOW else 0 for value in range(256))
SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")
SERIF_NAME = re.compile(
    r"times|roman|georgia|garamond|palatino|cambria|bookman|baskerville"
    r"|century|stix|^cm(?:r|mi|bx|ti|sl)\d|^lmroman",
    re.IGNORECASE,
)
WORD_BOX = re.compile(
    r'<word xMin="[\d.]+" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</word>'
)
PGM_HEADER = re.compile(rb"P5\s+(\d+)\s+(\d+)\s+(\d+)\s")
PAGES_LINE = re.compile(r"^Pages:\s+(\d+)$", re.MULTILINE)


class CheckError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Finding:
    source: str
    check: str
    detail: str


@dataclass(frozen=True, slots=True)
class Options:
    min_text_pt: float
    max_margin_pt: float
    scale: float
    allow_raster: bool
    allow_fonts: re.Pattern[str] | None


@dataclass(frozen=True, slots=True)
class Page:
    width: int
    height: int
    pixels: bytes


def poppler(args: list[str]) -> bytes:
    try:
        result = subprocess.run(
            args, capture_output=True, timeout=POPPLER_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CheckError(
            f"{args[0]} could not run: {error}; install poppler"
        ) from error
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace").strip()
        raise CheckError(f"{args[0]} failed: {stderr}")
    return bytes(result.stdout)


def poppler_text(args: list[str]) -> str:
    return poppler(args).decode("utf-8", "replace")


def table_body(output: str) -> list[str]:
    lines = output.splitlines()
    if len(lines) < 2:
        raise CheckError(f"unexpected poppler table: {output!r}")
    return [line for line in lines[2:] if line.strip()]


def table_rows(output: str) -> list[dict[str, str]]:
    body = table_body(output)
    header, rule = output.splitlines()[:2]
    spans = [(m.start(), m.end()) for m in re.finditer(r"-+", rule)]
    names = [header[start:end].strip() for start, end in spans]
    return [
        {name: line[start:end].strip() for name, (start, end) in zip(names, spans)}
        for line in body
    ]


def is_serif(name: str) -> bool:
    lowered = name.lower()
    if "serif" in lowered:
        return "sans" not in lowered
    return SERIF_NAME.search(name) is not None


def font_problems(row: dict[str, str], options: Options) -> list[str]:
    name = SUBSET_PREFIX.sub("", row["name"])
    allowed = options.allow_fonts is not None and options.allow_fonts.search(name)
    problems = [
        (row["emb"] != "yes", f"{name} is not embedded"),
        (row["type"] == "Type 3", f"{name} is a Type 3 font; set pdf.fonttype to 42"),
        (
            is_serif(name) and not allowed,
            f"{name} is a serif face; use Arial or Helvetica",
        ),
    ]
    return [detail for failed, detail in problems if failed]


def font_findings(source: str, path: Path, options: Options) -> list[Finding]:
    rows = table_rows(poppler_text(["pdffonts", str(path)]))
    return [
        Finding(source, "font", detail)
        for row in rows
        for detail in font_problems(row, options)
    ]


def raster_findings(source: str, path: Path, options: Options) -> list[Finding]:
    if options.allow_raster:
        return []
    lines = table_body(poppler_text(["pdfimages", "-list", str(path)]))
    rows = [line.split() for line in lines]
    return [
        Finding(source, "raster", f"page {row[0]}: {row[3]}x{row[4]} image")
        for row in rows
        if row[2] == "image"
    ]


def page_count(info: str) -> int:
    match = PAGES_LINE.search(info)
    if match is None:
        raise CheckError(f"pdfinfo reported no page count: {info!r}")
    return int(match.group(1))


def page_findings(source: str, path: Path) -> list[Finding]:
    pages = page_count(poppler_text(["pdfinfo", str(path)]))
    if pages == 1:
        return []
    return [Finding(source, "pages", f"{pages} pages; a figure file holds one")]


def text_findings(source: str, path: Path, options: Options) -> list[Finding]:
    boxes = poppler_text(["pdftotext", "-bbox", str(path), "-"])
    heights = [
        ((float(y_max) - float(y_min)) * options.scale, word)
        for y_min, y_max, word in WORD_BOX.findall(boxes)
    ]
    small = sorted(entry for entry in heights if entry[0] < options.min_text_pt)
    if not small:
        return []
    height, word = small[0]
    detail = (
        f"{len(small)} words below {options.min_text_pt:g} pt at scale "
        f"{options.scale:g}; smallest '{word}' at {height:.1f} pt"
    )
    return [Finding(source, "text", detail)]


def parse_pgm(data: bytes) -> Page:
    match = PGM_HEADER.match(data)
    if match is None:
        raise CheckError("pdftoppm returned no greyscale page")
    width, height = int(match.group(1)), int(match.group(2))
    pixels = data[match.end() : match.end() + width * height]
    if len(pixels) != width * height:
        raise CheckError("pdftoppm returned a truncated page")
    return Page(width, height, pixels)


def ink_bounds(page: Page) -> tuple[int, int, int, int] | None:
    ink = page.pixels.translate(INK_TABLE)
    rows = [ink[y * page.width : (y + 1) * page.width] for y in range(page.height)]
    inked = [y for y, row in enumerate(rows) if 1 in row]
    if not inked:
        return None
    left = min(rows[y].find(1) for y in inked)
    right = max(rows[y].rfind(1) for y in inked)
    return left, inked[0], right, inked[-1]


def margin_findings(source: str, path: Path, options: Options) -> list[Finding]:
    args = ["pdftoppm", "-r", str(RENDER_DPI), "-gray", "-f", "1", "-l", "1", str(path)]
    page = parse_pgm(poppler(args))
    bounds = ink_bounds(page)
    if bounds is None:
        return [Finding(source, "blank", "page 1 has no ink")]
    left, top, right, bottom = bounds
    margins = {
        "left": left * PIXEL_PT,
        "top": top * PIXEL_PT,
        "right": (page.width - 1 - right) * PIXEL_PT,
        "bottom": (page.height - 1 - bottom) * PIXEL_PT,
    }
    limit = options.max_margin_pt
    return [
        Finding(source, "margin", f"{side} margin {value:.1f} pt; limit {limit:g} pt")
        for side, value in margins.items()
        if value > limit
    ]


def check(path: Path, options: Options) -> list[Finding]:
    if not path.is_file():
        raise CheckError(f"no such file: {path}")
    source = str(path)
    return [
        *page_findings(source, path),
        *font_findings(source, path, options),
        *raster_findings(source, path, options),
        *text_findings(source, path, options),
        *margin_findings(source, path, options),
    ]


def render(findings: list[Finding], as_json: bool) -> str:
    if as_json:
        return json.dumps([asdict(f) for f in findings], indent=2)
    lines = [f"{f.source}: {f.check} {f.detail}" for f in findings]
    return "\n".join([*lines, f"{len(findings)} findings"])


def positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(f"{value} is not above zero")
    return number


def font_pattern(value: str) -> re.Pattern[str]:
    try:
        return re.compile(value, re.IGNORECASE)
    except re.error as error:
        raise argparse.ArgumentTypeError(f"bad pattern {value!r}: {error}") from error


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check figure PDFs for raster plots, bad fonts, small text and loose margins."
    )
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument(
        "--min-text-pt", type=positive_float, default=DEFAULT_MIN_TEXT_PT
    )
    parser.add_argument(
        "--max-margin-pt", type=positive_float, default=DEFAULT_MAX_MARGIN_PT
    )
    parser.add_argument("--scale", type=positive_float, default=1.0)
    parser.add_argument("--allow-raster", action="store_true")
    parser.add_argument("--allow-font", type=font_pattern, default=None)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    options = Options(
        args.min_text_pt,
        args.max_margin_pt,
        args.scale,
        args.allow_raster,
        args.allow_font,
    )
    try:
        findings = [finding for path in args.paths for finding in check(path, options)]
    except CheckError as error:
        print(f"figure-check: {error}", file=sys.stderr)
        return EXIT_ERROR
    print(render(findings, args.json))
    return EXIT_FINDINGS if findings else EXIT_CLEAN


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
