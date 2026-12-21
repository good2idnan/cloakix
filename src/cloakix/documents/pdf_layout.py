"""Rebuild simple page geometry from masked lines and trusted local fonts."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._core import DocumentError


@dataclass(frozen=True)
class Line:
    x: float
    baseline: float  # points from the top
    size: float
    style: str = ""
    width: float = 0  # OCR text box


_FONTS = {
    "arabic": ("C:/Windows/Fonts/arial.ttf", "NotoSansArabic-Regular.ttf", "DejaVuSans.ttf"),
    "hindi": ("C:/Windows/Fonts/Nirmala.ttc", "NotoSansDevanagari-Regular.ttf"),
    "latin": ("C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf"),
}


def _font(family: str) -> Path:
    configured = os.environ.get("CLOAKIX_FONT_" + family.upper())
    if configured:
        if Path(configured).is_file():
            return Path(configured)
        raise DocumentError("font_required")
    for location in _FONTS[family]:
        if location.startswith("C:/"):
            if os.name == "nt" and Path(location).is_file():
                return Path(location)
            continue
        for name in ("noto", "dejavu"):
            path = Path("/usr/share/fonts/truetype") / name / location
            if path.is_file():
                return path
    raise DocumentError("font_required")


class PageWriter:
    def __init__(self) -> None:
        from fpdf import FPDF

        self.doc: Any = FPDF(unit="pt")
        self.doc.set_auto_page_break(False)
        self.doc.set_margins(0, 0, 0)
        self.doc.c_margin = 0

    def _select(self, text: str, style: str, size: float) -> None:
        if all(32 <= ord(c) <= 126 or 161 <= ord(c) <= 255 for c in text):
            self.doc.set_text_shaping(False)
            self.doc.set_font("Helvetica", style, size)
            return
        family = "hindi" if re.search(r"[\u0900-\u097f]", text) else "arabic"
        for name in (family, "latin"):
            if name not in self.doc.fonts:
                self.doc.add_font(name, fname=_font(name))
        self.doc.set_font(family, size=size)
        self.doc.set_fallback_fonts(["latin"])
        self.doc.set_text_shaping(True)
        if any(not any(ord(c) in self.doc.fonts[n].cmap for n in (family, "latin")) for c in text):
            raise DocumentError("font_required")

    def add(self, text: str, size: tuple[float, float], lines: list[Line], preserve: bool) -> None:
        values = text.splitlines()
        if not text.strip() or len(values) > 50:
            raise DocumentError("unsupported_layout")
        width, height = size if preserve else (612, 792)
        self.doc.add_page(format=(width, height))
        if not preserve or len(lines) != len(values):
            lines = [Line(42, 46 + i * 14, 11) for i in range(len(values))]
        for value, line in zip(values, lines, strict=True):
            if not value:
                continue
            x, y = line.x, line.baseline
            points = line.size
            if not (0 < points <= 240 and 0 <= x < width and points <= y <= height):
                raise DocumentError("unsupported_layout")
            self._select(value, line.style, points)
            available = width - x
            if line.width:
                available = min(line.width, available)
            actual = self.doc.get_string_width(value)
            if actual > available:
                points *= available / actual
                if points < 5:
                    raise DocumentError("unsupported_layout")
                self.doc.set_font_size(points)
            rtl = bool(line.width and re.search(r"[\u0600-\u06ff]", value))
            self.doc.set_xy(x, y - 0.8 * points)
            self.doc.cell(available, points, value, align="R" if rtl else "L")

    def finish(self) -> bytes:
        result = bytes(self.doc.output())
        if any(getattr(font, "missing_glyphs", []) for font in self.doc.fonts.values()):
            raise DocumentError("font_required")
        return result

    @staticmethod
    def verify(expected: str, extracted: str) -> None:
        # Shaping can reorder glyphs and combine characters. Latin pages
        # must round trip. For complex scripts check replacement counts.
        if re.search(r"[\u0600-\u06ff\u0900-\u097f]", expected):
            if expected.count("REDACTED") != extracted.count("REDACTED"):
                raise DocumentError("output_mismatch")
        elif extracted.split() != expected.split():
            raise DocumentError("output_mismatch")
