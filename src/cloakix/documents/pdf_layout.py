"""Write masked lines to a new PDF with trusted local fonts."""

from __future__ import annotations

import os
import re
import unicodedata
from contextlib import suppress
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any

from ._core import DocumentError
from .pdf_text import Line, Span

_FONTS = {
    "arabic": ("C:/Windows/Fonts/arial.ttf", "NotoSansArabic-Regular.ttf", "DejaVuSans.ttf"),
    "hindi": ("C:/Windows/Fonts/Nirmala.ttc", "NotoSansDevanagari-Regular.ttf"),
    "latin": ("C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf"),
    "symbols": ("C:/Windows/Fonts/seguisym.ttf", "NotoSansSymbols2-Regular.ttf", "DejaVuSans.ttf"),
}
_MARGIN = 18  # points that masked text may grow towards the edge of the page
_SMALLEST = 5  # points, before a long line is squeezed instead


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


def _built_in(text: str) -> bool:
    """Can the Helvetica of every PDF reader show this text?"""
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


class PageWriter:
    def __init__(self) -> None:
        from fpdf import FPDF

        self.doc: Any = FPDF(unit="pt")
        self.doc.set_auto_page_break(False)
        self.doc.set_margins(0, 0, 0)
        self.doc.c_margin = 0
        self.doc.core_fonts_encoding = "windows-1252"
        self.doc.str_alias_nb_pages = ""  # "{nb}" is ordinary text here
        self.doc.set_author("Cloakix")

    def _load(self, *names: str) -> list[str]:
        for name in names:
            if name not in self.doc.fonts:
                self.doc.add_font(name, fname=_font(name))
        return list(names)

    def _families(self, text: str) -> list[str]:
        names = self._load("hindi" if re.search(r"[\u0900-\u097f]", text) else "arabic", "latin")
        if any(unicodedata.category(ch)[0] == "S" and not self._shows(ch, names) for ch in text):
            with suppress(DocumentError):
                names += self._load("symbols")
        return names

    def _shows(self, letter: str, names: list[str]) -> bool:
        return any(ord(letter) in self.doc.fonts[name].cmap for name in names)

    def drawable(self, text: str) -> str:
        """Replace symbols that no font here has. Letters without a font stop the file."""
        if _built_in(text):
            return text
        names = self._families(text)
        missing = {ch for ch in text if not self._shows(ch, names)}
        if any(unicodedata.category(ch)[0] in "LMN" for ch in missing):
            raise DocumentError("font_required")
        return "".join("•" if ch in missing else ch for ch in text)

    def _select(self, text: str, style: str, size: float, rtl: bool = False) -> None:
        if _built_in(text):
            self.doc.set_text_shaping(False)
            self.doc.set_font("Helvetica", style, size)
            return
        names = self._families(text)
        self.doc.set_font(names[0], size=size)
        self.doc.set_fallback_fonts(names[1:])
        self.doc.set_text_shaping(True, direction="rtl" if rtl else "ltr")

    def _width(self, spans: list[Span], scale: float = 1, rtl: bool = False) -> float:
        total = 0.0
        for span in spans:
            self._select(span.text, span.style, span.size * scale, rtl)
            total += self.doc.get_string_width(span.text)
        return total

    def fit(self, rows: list[list[Line]]) -> None:
        """Choose font scales that give the lines about their original width.

        Text of one kind gets one scale, so that short words do not differ in size.
        """
        kinds: dict[tuple[float, str, bool], list[tuple[Line, float]]] = {}
        for row in rows:
            for line in row:
                kind = (round(line.size, 1), line.spans[0].style, line.rtl)
                kinds.setdefault(kind, []).append((line, self._width(line.spans, rtl=line.rtl)))
        for lines in kinds.values():
            total = sum(natural for _, natural in lines)
            usual = sum(line.right - line.left for line, _ in lines) / total if total else 1
            for line, natural in lines:
                own = (line.right - line.left) / natural if natural else 1
                ratio = own if own < 0.88 * usual else usual  # a narrower font of the same size
                line.scale = 1 if ratio > 0.98 else max(ratio, 0.3)

    def add_page(self, size: tuple[float, float], rows: list[list[Line]]) -> int:
        """Draw every line where it was, on a page of the same size. Return the page count."""
        self.doc.add_page(format=size)
        # Lines that keep their right edge and grow to the left: Arabic, and cells beside it.
        fixed = {line for row in rows for line in row if line.rtl or row[0].left > row[-1].left}
        for n, row in enumerate(rows):
            around = [line for near in rows[max(0, n - 3) : n + 4] for line in near]
            for line in row:
                low, high = min(line.left, _MARGIN), max(line.right, size[0] - _MARGIN)
                for other in around:
                    if other is line or abs(other.y - line.y) > 0.9 * max(other.size, line.size):
                        continue
                    if other.right <= line.left + 1:
                        low = max(low, _between(other, line, fixed))
                    elif other.left >= line.right - 1:
                        high = min(high, _between(line, other, fixed))
                self._draw(line, low, high, line in fixed)
        return 1

    def _draw(self, line: Line, low: float, high: float, fixed: bool) -> None:
        spans = [span for span in line.spans if span.text]
        room = max(line.right - low if fixed else high - line.left, 1)
        scale = line.scale
        width = self._width(spans, scale, line.rtl)
        if width > room:
            smallest = min(scale, _SMALLEST / line.size)
            shrunk = max(scale * room / width, smallest)
            width, scale = width * shrunk / scale, shrunk
        if width > room:
            self.doc.set_stretching(max(100 * room / width, 1))
            width = room
        x = line.right - width if fixed else line.left
        for span in spans:
            points = span.size * scale
            self._select(span.text, span.style, points, line.rtl)
            step = self.doc.get_string_width(span.text)
            self.doc.set_xy(x, span.y - 0.8 * points)
            self.doc.cell(step, points, span.text)
            x += step
        self.doc.set_stretching(100)

    def add_text(self, rows: list[list[Line]]) -> int:
        """Write plain lines from top to bottom, on as many pages as needed."""
        steps = [b[0].y - a[0].y for a, b in pairwise(rows)]
        usual = median(steps) if steps else 0
        lines: list[tuple[str, bool]] = []
        for n, row in enumerate(rows):
            if n and steps[n - 1] > max(1.5 * usual, 1.8 * row[0].size):
                lines.append(("", False))
            rtl = row[0].left > row[-1].left if len(row) > 1 else row[0].rtl
            lines += ((text, rtl) for text in self._wrap(row_text(row), rtl))
        for n, (text, rtl) in enumerate(lines or [("", False)]):
            if n % 50 == 0:
                self.doc.add_page(format=(612, 792))
            if text:
                self._select(text, "", 11, rtl)
                self.doc.set_xy(42, 46 + n % 50 * 14 - 8.8)
                self.doc.cell(528, 11, text, align="R" if rtl else "L")
        return max(len(lines) - 1, 0) // 50 + 1

    def _wrap(self, text: str, rtl: bool) -> list[str]:
        def width(part: str) -> float:
            return self._width([Span(part, 0, 11)], rtl=rtl)

        if width(text) <= 528:
            return [text]
        lines, room = [""], 528.0
        for word in text.split(" "):
            needed = width(word + " ")
            if needed > 528:  # no space in it, such as a long web address
                size = max(1, int(len(word) * 500 / needed))
                pieces = [word[n : n + size] for n in range(0, len(word), size)]
                lines += pieces[:-1]
                word, needed = pieces[-1], width(pieces[-1] + " ")
                room = 0
            if needed > room:
                lines.append("")
                room = 528
            lines[-1] += word + " "
            room -= needed
        return [line.rstrip() for line in lines if line.strip()]

    def finish(self) -> bytes:
        result = bytes(self.doc.output())
        if any(getattr(font, "missing_glyphs", []) for font in self.doc.fonts.values()):
            raise DocumentError("font_required")
        return result


def _between(a: Line, b: Line, fixed: set[Line]) -> float:
    """How far may two neighbours grow towards each other?"""
    gap = 0.3 * min(a.size, b.size)
    if b in fixed and a not in fixed:
        return (a.right + b.left) / 2
    return a.right + gap if b in fixed else b.left - gap


def row_text(row: list[Line]) -> str:
    return "   ".join(line.text for line in row if line.text.strip())


def page_text(rows: list[list[Line]]) -> str:
    return "\n".join(filter(None, map(row_text, rows)))
