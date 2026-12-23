"""Read a PDF page the way a person does: visible letters only, in reading order.

A PDF stores drawing commands, not text. Letters can be drawn in any order, spread apart or
covered by a black box. Detection needs whole values in reading order, so this module
rebuilds each line from the position of its letters and drops what a reader cannot see.
"""

from __future__ import annotations

import ctypes
import math
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from itertools import pairwise
from statistics import median
from threading import Lock
from typing import Any

import pypdfium2.raw as c
from fpdf.bidi import BidiParagraph
from fpdf.enums import TextDirection
from PIL import Image, ImageChops

from ._core import MAX_RECORD, DocumentError

# PDFium's native API must not be called concurrently from multiple threads.
LOCK = Lock()
Box = tuple[float, float, float, float]  # left, top, right, bottom in points from the top left

_SCALE = 2  # pixels per point when checking what is visible
_UNREADABLE = "\ufffd"
# Word's symbol fonts use private codes. Keep the marks that carry a meaning.
_SYMBOLS = {0xF0FC: "✓", 0xF0FB: "✗", 0xF0FE: "☑", 0xF0A8: "□", 0xF06F: "□", 0xF0E0: "→"}
_LEFT, _RIGHT = "([{<«‹≤", ")]}>»›≥"
_MIRROR = str.maketrans(_LEFT + _RIGHT, _RIGHT + _LEFT)


@dataclass(slots=True)
class Glyph:
    text: str  # one letter, or several for a combined shape
    x: float  # where the pen started, which gives the order on a line
    left: float
    right: float
    y: float  # baseline, points from the top of the page
    size: float
    style: str
    ink: Box
    upright: bool
    order: int  # position in the list of letters PDFium reports


@dataclass
class Span:
    """Neighbouring text in one style."""

    text: str
    y: float
    size: float
    style: str = ""


@dataclass(eq=False)
class Line:
    """Text on one baseline without a wide gap: a full line, a table cell or a label."""

    left: float
    right: float
    y: float
    size: float
    spans: list[Span]
    rtl: bool = False
    first: float = 0  # width of its first word
    before: float = -math.inf  # where the text to its left ends and to its right begins
    after: float = math.inf
    scale: float = 1  # set by the writer to keep the original width

    @property
    def text(self) -> str:
        return "".join(s.text for s in self.spans)


@dataclass
class Page:
    size: tuple[float, float]
    glyphs: list[Glyph] = field(default_factory=list)
    spaces: list[tuple[float, float, float]] = field(default_factory=list)  # y, middle, width
    everything: str = ""  # every letter in the file, hidden ones too, for the second reader
    doubled: str = ""  # letters drawn again at the same place, to look bold
    pictures: list[Box] = field(default_factory=list)
    blank: bool = False


_Owned = tuple[list[Glyph], list[tuple[float, float, float]]]  # letters and spaces of one object


@dataclass
class _Chunk:
    """Letters and spaces (None) up to a gap that may separate two cells."""

    cells: list[Glyph | None]
    left: float
    right: float
    split: bool = True  # surely another cell than the chunk before it


def direction(text: str) -> str:
    """Classify one letter: R right-to-left, L left-to-right, N digit, s separator, o other."""
    kind = unicodedata.bidirectional(text[:1])
    return {"R": "R", "AL": "R", "L": "L", "EN": "N", "AN": "N"}.get(
        kind, "s" if kind in ("ES", "CS", "ET") else "o"
    )


def _character(code: int, unmapped: bool) -> str:
    if code in (0, 0xFFFD, 0xFFFE, 0xFFFF) or unmapped:
        return _UNREADABLE
    if 0xE000 <= code <= 0xF8FF:
        return _SYMBOLS.get(code, _UNREADABLE)
    text = chr(code)
    kind = unicodedata.category(text)
    if kind in ("Zs", "Zl", "Zp", "Cc"):
        return " "
    if kind == "Cf" or 0xFE00 <= code <= 0xFE0F:  # invisible marks and variation selectors
        return ""
    if code in (0x2010, 0x2011):  # hyphens that look like "-"
        return "-"
    if 0xFB00 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:  # ligatures and Arabic shapes
        return unicodedata.normalize("NFKC", text)
    return text


def _style(layer: Any, index: int) -> str:
    name = ctypes.create_string_buffer(256)
    c.FPDFText_GetFontInfo(layer, index, name, 256, ctypes.c_int())
    font = name.value.decode("utf-8", "replace").lower()
    bold = c.FPDFText_GetFontWeight(layer, index) >= 600 or re.search("bold|black|heavy", font)
    return ("B" if bold else "") + ("I" if re.search("italic|oblique", font) else "")


class _View:
    """Convert PDF coordinates to points from the top left of the page as it is shown."""

    def __init__(self, page: Any) -> None:
        width, height = page.get_size()
        x, y = ctypes.c_int(), ctypes.c_int()

        def shown(px: float, py: float) -> tuple[float, float]:
            size = round(width * 100), round(height * 100)
            c.FPDF_PageToDevice(page, 0, 0, *size, 0, px, py, x, y)
            return x.value / 100, y.value / 100

        self.x, self.y = shown(0, 0)
        ax, ay = shown(1000, 0)
        bx, by = shown(0, 1000)
        self.a, self.b = (ax - self.x) / 1000, (ay - self.y) / 1000
        self.c, self.d = (bx - self.x) / 1000, (by - self.y) / 1000

    def turn(self, x: float, y: float) -> tuple[float, float]:
        return self.a * x + self.c * y, self.b * x + self.d * y

    def point(self, x: float, y: float) -> tuple[float, float]:
        dx, dy = self.turn(x, y)
        return self.x + dx, self.y + dy

    def box(self, x0: float, y0: float, x1: float, y1: float) -> Box:
        (ax, ay), (bx, by) = self.point(x0, y0), self.point(x1, y1)
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)


def _address(pointer: Any) -> int | None:
    return ctypes.cast(pointer, ctypes.c_void_p).value


def _letters(
    page: Any, found: Page, view: _View, shapes: set[str], texts: list[Any]
) -> list[Glyph]:
    layer = page.get_textpage()
    try:
        count = layer.count_chars()
        if count > 2 * MAX_RECORD:
            raise DocumentError("record_limit")
        x, y = ctypes.c_double(), ctypes.c_double()
        x0, x1, y0, y1 = (ctypes.c_double() for _ in range(4))
        box, matrix = c.FS_RECTF(), c.FS_MATRIX()
        styles: dict[int | None, str] = {}
        glyphs: list[Glyph] = []
        owned: dict[int | None, _Owned] = {}
        previous: tuple[Any, ...] = ()
        high = 0
        for i in range(count):
            if c.FPDFText_IsGenerated(layer, i) == 1:
                continue  # PDFium's guess at a space or line break. Lines are rebuilt below.
            code = c.FPDFText_GetUnicode(layer, i)
            if 0xD800 <= code < 0xDC00:  # Windows reports large codes as two halves
                high = code
                continue
            if 0xDC00 <= code < 0xE000:
                code = 0x10000 + ((high - 0xD800) << 10) + code - 0xDC00
            # PDFium replaces a hyphen at the end of a line with a control code.
            hyphen = c.FPDFText_IsHyphen(layer, i) == 1 or code == 0xAD
            unmapped = c.FPDFText_HasUnicodeMapError(layer, i) == 1
            text = "-" if hyphen else _character(code, unmapped)
            if not text:
                continue
            c.FPDFText_GetCharOrigin(layer, i, x, y)
            c.FPDFText_GetLooseCharBox(layer, i, box)
            left, _, right, _ = view.box(box.left, box.bottom, box.right, box.top)
            pen, baseline = view.point(x.value, y.value)
            owner = _address(c.FPDFText_GetTextObject(layer, i))
            letters, spaces = owned.setdefault(owner, ([], []))
            if text == " ":
                spaces.append((baseline, (left + right) / 2, right - left))
                continue
            place = (owner, round(left, 2), round(right, 2), round(baseline, 2))
            if place == previous:  # another letter of the same combined shape
                glyphs[-1].text += text
                continue
            previous = place
            c.FPDFText_GetMatrix(layer, i, matrix)
            c.FPDFText_GetCharBox(layer, i, x0, x1, y0, y1)
            if owner not in styles:
                styles[owner] = _style(layer, i)
            points = c.FPDFText_GetFontSize(layer, i)
            along, slope = view.turn(matrix.a * points, matrix.b * points)
            height = -view.turn(matrix.c * points, matrix.d * points)[1]
            ink = view.box(x0.value, y0.value, x1.value, y1.value)
            upright = along > 0 and height > 0 and abs(slope) < 0.02 * along
            glyphs.append(
                Glyph(text, pen, left, right, baseline, abs(height), styles[owner], ink, upright, i)
            )
            letters.append(glyphs[-1])
    finally:
        layer.close()
    _restore(texts, owned, glyphs, found, view, count)
    for _, spaces in owned.values():
        found.spaces += spaces
    return _combined(glyphs, shapes)


def _restore(
    texts: list[Any],
    owned: dict[int | None, _Owned],
    glyphs: list[Glyph],
    found: Page,
    view: _View,
    count: int,
) -> None:
    """Add the text PDFium leaves out because the same words stand close before it.

    It means bold text that is drawn twice, but it also skips a long remark that is
    repeated in the next table row.
    """
    recent: dict[int | None, list[tuple[Box, _Owned]]] = {}
    total = count
    for item in texts:
        holder = item.container
        before = recent.setdefault(_address(holder.raw) if holder else None, [])
        area, owner = item.get_bounds(), _address(item.raw)
        mine = owned.get(owner)
        if mine is None:
            twins = [
                (other, own)
                for other, own in before
                if abs(other[2] - other[0] - area[2] + area[0]) < 0.01
                and abs(other[3] - other[1] - area[3] + area[1]) < 0.01
            ]
            if len({"".join(g.text for g in own[0]) for _, own in twins}) != 1:
                continue  # nothing to print, or unclear. The second reader notices the latter.
            other, (letters, spaces) = twins[-1]
            total += len(letters)
            if total > 2 * MAX_RECORD:
                raise DocumentError("record_limit")
            dx, dy = area[0] - other[0], area[1] - other[1]
            while holder:
                m = holder.get_matrix()
                dx, dy = dx * m.a + dy * m.c, dx * m.b + dy * m.d
                holder = holder.container
            dx, dy = view.turn(dx, dy)
            if letters and abs(dy) < 0.5 * letters[0].size:
                found.doubled += "".join(g.text for g in letters)
                mine = letters, spaces
            else:
                mine = (
                    [_moved(g, dx, dy, total) for g in letters],
                    [(y + dy, x + dx, width) for y, x, width in spaces],
                )
                glyphs += mine[0]
                owned[owner] = mine
        before.append((area, mine))
        del before[:-5]


def _moved(g: Glyph, dx: float, dy: float, order: int) -> Glyph:
    ink = g.ink[0] + dx, g.ink[1] + dy, g.ink[2] + dx, g.ink[3] + dy
    return replace(
        g,
        x=g.x + dx,
        left=g.left + dx,
        right=g.right + dx,
        y=g.y + dy,
        ink=ink,
        order=order + g.order,
    )


def _combined(glyphs: list[Glyph], shapes: set[str]) -> list[Glyph]:
    """Put the letters of combined Arabic shapes, as in "الله", into reading order.

    PDFium usually reports them reversed. ``shapes`` holds the right order from the fonts.
    Some fonts store the last letter of a shape apart: without ink, or only as its dots.
    """
    places: dict[tuple[int, int], list[Glyph]] = {}
    rest = []
    previous = None
    for g in glyphs:
        if direction(g.text) != "R":
            continue
        if len(g.text) > 1 and g.text not in shapes:
            g.text = g.text[::-1]
        flat = g.ink[2] - g.ink[0] < 0.05 or g.ink[3] - g.ink[1] < 0.05
        if flat or (previous and abs(g.y - previous.y) > 0.02 * g.size):
            rest.append(g)
        previous = g
        for n in range(int(g.left // 8), min(int(g.right // 8), int(g.left // 8) + 9) + 1):
            place = places.setdefault((int(g.y // 8), n), [])
            if len(place) < 50:
                place.append(g)
    joined = set()
    for g in rest:
        middle, row = (g.left + g.right) / 2, int(g.y // 8)
        for whole in (w for n in (-1, 0, 1) for w in places.get((row + n, int(middle // 8)), [])):
            inside = whole.left - 0.1 <= g.left and g.right <= whole.right + 0.1
            small = g.right - g.left < 0.6 * (whole.right - whole.left)
            close = abs(whole.y - g.y) < 0.42 * g.size
            if inside and small and close and id(whole) not in joined:
                whole.text += g.text
                joined.add(id(g))
                break
    return [g for g in glyphs if id(g) not in joined]


def _visible(page: Any, glyphs: list[Glyph], found: Page, texts: list[Any]) -> list[Glyph]:
    """Compare the page with and without its text. A letter that changes nothing is hidden."""

    def draw() -> Image.Image:
        bitmap = page.render(scale=_SCALE, grayscale=True)
        try:
            return bitmap.to_pil().copy()
        finally:
            bitmap.close()

    full = draw()
    low, top = full.getextrema()
    found.blank = low == top
    if not glyphs or not texts:
        return []
    for item in texts:
        c.FPDFPageObj_SetIsActive(item, False)
    try:
        drawn = ImageChops.difference(full, draw())
    finally:
        for item in texts:
            c.FPDFPageObj_SetIsActive(item, True)
    changed = drawn.point([0] * 12 + [255] * 244)
    arabic = any(direction(g.text) == "R" for g in glyphs)
    kept = []
    for g in glyphs:
        area = (
            max(0, math.floor(g.ink[0] * _SCALE)),
            max(0, math.floor(g.ink[1] * _SCALE)),
            min(full.width, math.ceil(g.ink[2] * _SCALE)),
            min(full.height, math.ceil(g.ink[3] * _SCALE)),
        )
        if area[0] >= area[2] or area[1] >= area[3]:
            continue  # no ink, or outside the page
        shown = changed.crop(area).histogram()[255]
        # The edge of a covering box can leave a sliver of a letter. That is not readable.
        if shown * 10 >= (area[2] - area[0]) * (area[3] - area[1]):
            if arabic and g.text in _LEFT + _RIGHT:
                g.text = _as_seen(g.text, drawn.crop(area))
            kept.append(g)
    return kept


def _as_seen(text: str, ink: Image.Image) -> str:
    """Tell "(" from ")" and "<" from ">" by their look. PDFium mixes them up beside Arabic."""
    if text in "≤≥":  # without the bar
        ink = ink.crop((0, 0, ink.width, max(1, round(ink.height * 0.7))))
    part = max(1, round(ink.height * 0.2))
    middle = (ink.height - part) // 2
    dots = ink.tobytes()

    def center(*rows: range) -> float | None:
        lines = [dots[y * ink.width : (y + 1) * ink.width] for r in rows for y in r]
        total = sum(map(sum, lines))
        return (
            sum(x * dot for line in lines for x, dot in enumerate(line)) / total if total else None
        )

    waist = center(range(middle, middle + part + 1))
    ends = center(range(part), range(ink.height - part, ink.height))
    if waist is None or ends is None or abs(waist - ends) < 0.1:
        return text
    points_left = waist < ends
    return text if (text in _LEFT) == points_left else text.translate(_MIRROR)


def font_shapes(font_map: bytes) -> set[str]:
    """List the letters behind each combined shape in a font's map from codes to text."""
    shapes = set()
    for code in re.findall(rb"<((?:[0-9A-Fa-f]{4})+)>", font_map):
        text = bytes.fromhex(code.decode()).decode("utf-16-be", "replace")
        plain = unicodedata.normalize("NFKC", text)
        if len(plain) > 1:
            shapes.add(plain)
    return shapes


def read_page(page: Any, shapes: set[str] | None = None) -> Page:
    """Collect the visible letters and the pictures of one PDFium page."""
    with LOCK:
        view = _View(page)
        found = Page(page.get_size())
        texts = list(page.get_objects(filter=[c.FPDF_PAGEOBJ_TEXT]))
        glyphs = _letters(page, found, view, shapes or set(), texts)
        found.everything = "".join(g.text for g in glyphs)
        found.glyphs = _visible(page, glyphs, found, texts)
        for item in page.get_objects(max_depth=1):
            form = item.type == c.FPDF_PAGEOBJ_FORM
            if item.type == c.FPDF_PAGEOBJ_IMAGE or (
                form and any(page.get_objects(filter=[c.FPDF_PAGEOBJ_IMAGE], form=item, level=1))
            ):
                found.pictures.append(view.box(*item.get_bounds()))
    return found


def build_rows(page: Page) -> list[list[Line]]:
    """Group visible letters into rows, and each row into lines or cells, in reading order."""
    if any(not g.upright for g in page.glyphs):
        raise DocumentError("unsupported_layout", "It has sideways, slanted or mirrored text.")
    kinds = "".join(direction(g.text) for g in page.glyphs)
    stepped = sum(
        _arabic(a, b) and b.order - a.order < 4 and abs(a.y - b.y) > 0.1 * a.size
        for a, b in pairwise(page.glyphs)
        if min(a.right, b.right) > max(a.left, b.left) - 0.2 * a.size
    )
    if stepped > 0.1 * kinds.count("R"):
        raise DocumentError("ambiguous_text", "Its Arabic lettering style cannot be read reliably.")
    mostly_rtl = kinds.count("R") > kinds.count("L")
    page.spaces.sort()
    rows = []
    for row in _baselines(page.glyphs):
        letters = _letters_in_order(row)
        if letters:
            low, high = min(g.y for g in row) - 1, max(g.y for g in row) + 1
            near = page.spaces[bisect_left(page.spaces, (low,)) : bisect_left(page.spaces, (high,))]
            rows.append((letters, sorted((x, width) for _, x, width in near)))
    # Most programs store a space between words. Then a gap without one separates two cells.
    gaps = [gap for letters, spaces in rows for gap in _gaps(letters, spaces) if gap[0] < 0.5]
    typed = sum(stored > 0 for _, stored in gaps) >= max(3, 0.5 * len(gaps))
    chunks = [_chunks(letters, spaces, typed) for letters, spaces in rows]
    cells = []
    for n, row_chunks in enumerate(chunks):
        near_chunks = [k for row in chunks[max(0, n - 4) : n] + chunks[n + 1 : n + 5] for k in row]
        cells.append(list(_cells(row_chunks, near_chunks)))
    lefts = sorted(min(g.left for g in cell if g) for row in cells for cell in row)
    rights = sorted(max(g.right for g in cell if g) for row in cells for cell in row)
    result = []
    for row_cells in cells:
        lines = [_line(cell, mostly_rtl, lefts, rights) for cell in row_cells]
        for a, b in pairwise(lines):
            a.after, b.before = b.left, a.right
        text = "".join(direction(ch) for line in lines for ch in line.text)
        if mostly_rtl or ("R" in text and "L" not in text):
            lines.reverse()
        result.append(lines)
    if sum(len(row) for row in result) > 5000:
        raise DocumentError("document_limit")
    return result


def _baselines(glyphs: Iterable[Glyph]) -> list[list[Glyph]]:
    strips: list[list[Glyph]] = []
    for g in sorted(glyphs, key=lambda g: g.y):
        if strips and g.y - strips[-1][0].y <= 0.12 * min(g.size, strips[-1][0].size):
            strips[-1].append(g)
        else:
            strips.append([g])
    rows: list[list[Glyph]] = []
    anchor = 0.0
    for strip in strips:
        strip.sort(key=lambda g: (g.x, g.left))
        size = max(g.size for g in strip)
        # Raised and lowered text, such as 1st or H2O, belongs to the line beside it.
        if rows:
            tall = max(size, max(g.size for g in rows[-1]))
            if strip[0].y - anchor <= 0.42 * tall and not _overlap(rows[-1], strip):
                if size >= tall:
                    anchor = strip[0].y
                rows[-1] = sorted(rows[-1] + strip, key=lambda g: (g.x, g.left))
                continue
        rows.append(strip)
        anchor = strip[0].y
    return rows


def _overlap(first: list[Glyph], second: list[Glyph]) -> bool:
    i = j = 0
    while i < len(first) and j < len(second):
        a, b = first[i], second[j]
        if min(a.right, b.right) - max(a.left, b.left) > 0.3 * min(
            a.right - a.left, b.right - b.left
        ):
            return True
        if a.right < b.right:
            i += 1
        else:
            j += 1
    return False


def _without_blanks(row: list[Glyph]) -> list[Glyph]:
    """Drop the dots or underscores of a blank that was filled in."""
    blanks = [g for g in row if g.text in "._…"]
    runs: list[list[Glyph]] = [[]]
    for g in blanks:
        if runs[-1] and g.left - runs[-1][-1].right > 0.3 * g.size:
            runs.append([])
        runs[-1].append(g)
    texts = [g for g in row if g.text not in "._…"]
    filled: set[int] = set()
    for run in runs:
        if sum(3 if g.text == "…" else 1 for g in run) > 3 and any(
            min(run[-1].right, g.right) - max(run[0].left, g.left) > 0.1 * g.size for g in texts
        ):
            filled.update(map(id, run))
    return [g for g in row if id(g) not in filled] if filled else row


def _hidden_under(small: Glyph, large: Glyph) -> bool:
    """Is a punctuation mark printed on top of a letter?"""
    a, b = small.ink, large.ink
    across = min(a[2], b[2]) - max(a[0], b[0])
    down = min(a[3], b[3]) - max(a[1], b[1])
    return across > 0.6 * (a[2] - a[0]) and down > 0.6 * (a[3] - a[1])


def _letters_in_order(row: list[Glyph]) -> list[Glyph]:
    """Join accents to their letters and refuse text that is printed over other text."""
    letters: list[Glyph] = []
    marks = []
    flowing = 0
    for g in _without_blanks(row):
        if unicodedata.category(g.text[0]) == "Mn":
            marks.append(g)
            continue
        before = max(letters[-3:], key=lambda o: o.right, default=None)
        if before is not None:
            narrow = min(before.right - before.left, g.right - g.left)
            if min(before.right, g.right) - g.left > 0.6 * narrow > 0.1:
                if g.text == before.text:
                    continue  # drawn twice to look bold, or as a shadow
                if not g.text.isalnum() and _hidden_under(g, before):
                    continue
                if not before.text.isalnum() and _hidden_under(before, g):
                    letters.remove(before)
                    letters.append(g)
                    continue
                # A few Arabic letters flow over their neighbour, such as those of "في".
                flowing += 1
                if not _arabic(before, g) or flowing > 2 + len(row) / 8:
                    raise DocumentError("ambiguous_text", "Some text is printed over other text.")
        letters.append(g)
    centers = [(g.left + g.right) / 2 for g in letters]
    for mark in marks if letters else ():
        x = (mark.left + mark.right) / 2
        n = bisect_right(centers, x)
        near = [k for k in (n - 1, n) if 0 <= k < len(letters)]
        letters[min(near, key=lambda k: abs(centers[k] - x))].text += mark.text
    return letters


def _arabic(a: Glyph, b: Glyph) -> bool:
    return direction(a.text) == direction(b.text) == "R"


def _usual_gap(letters: list[Glyph]) -> float:
    """Space between letters inside a word. Spread-out text has a wide one everywhere."""
    close = [b.left - a.right for a, b in pairwise(letters) if b.left - a.right < a.size]
    return max(0.0, median(close)) if len(close) >= 5 else 0.0


def _stored(a: Glyph, b: Glyph, spaces: list[tuple[float, float]]) -> tuple[bool, float]:
    """Is there a space character between two letters, and how wide is it?

    In Arabic text PDFium reports the width as zero.
    """
    start = bisect_left(spaces, ((a.left + a.right) / 2,))
    end = bisect_left(spaces, ((b.left + b.right) / 2,))
    return end > start, sum(width for _, width in spaces[start:end])


def _gaps(letters: list[Glyph], spaces: list[tuple[float, float]]) -> Iterable[tuple[float, float]]:
    usual = _usual_gap(letters)
    edge = letters[0].right
    for a, b in pairwise(letters):
        gap = (b.left - edge - usual) / max(a.size, b.size)
        edge = max(edge, b.right)
        if gap > 0.17:
            yield gap, _stored(a, b, spaces)[1]


def _chunks(letters: list[Glyph], spaces: list[tuple[float, float]], typed: bool) -> list[_Chunk]:
    usual = _usual_gap(letters)
    # Some Arabic fonts have narrow spaces. The spaces PDFium found show how narrow.
    known = [
        (b.left - a.right) / min(a.size, b.size)
        for a, b in pairwise(letters)
        if _stored(a, b, spaces)[0]
    ]
    narrow = min(0.17, max(0.11, 0.7 * median(known))) if known else 0.17
    chunks = [_Chunk([letters[0]], letters[0].left, letters[0].right)]
    for a, b in pairwise(letters):
        size = max(a.size, b.size)
        gap, (stored, width) = b.left - chunks[-1].right - usual, _stored(a, b, spaces)
        cells = chunks[-1].cells
        arabic = "R" in (direction(a.text), direction(b.text))
        if arabic:  # long strokes can bridge the gap, and some fonts have narrow spaces
            gap = min(gap, b.ink[0] - a.ink[2])
        if gap > 1.25 * size:
            chunks.append(_Chunk([b], b.left, b.right))
            continue
        # Between words there is at least 0.13 of the size, and inside a word at most 0.05.
        least = (narrow if arabic else 0.12) * min(a.size, b.size)
        # In Arabic text PDFium can report a stored space one letter too far.
        space = gap > least or (stored and gap > (0.1 if arabic else 0.06) * size)
        missing = typed and not stored and not arabic
        if space and gap - width > (0.17 if missing else 0.5) * size:
            chunks.append(_Chunk([b], b.left, b.right, split=False))
            continue
        if space or _raised(a, b, cells):
            cells.append(None)
        cells.append(b)
        chunks[-1].left = min(chunks[-1].left, b.left)
        chunks[-1].right = max(chunks[-1].right, b.right)
    return chunks


def _raised(a: Glyph, b: Glyph, cells: list[Glyph | None]) -> bool:
    """Keep a note number apart from the value before it, as in 0551234567¹. Not in m²."""
    if not b.text[0].isdigit() or a.y - b.y < 0.15 * a.size:
        return False
    return a.text[-1].isdigit() or len(cells) - 1 - _last_space(cells) > 2


def _last_space(cells: list[Glyph | None]) -> int:
    return max((n for n, g in enumerate(cells) if g is None), default=-1)


def _cells(row: list[_Chunk], near: list[_Chunk]) -> Iterable[list[Glyph | None]]:
    """Join chunks again unless the gap is wide or lines up with a cell nearby."""
    current = list(row[0].cells)
    for a, b in pairwise(row):
        beside = sum(
            abs(b.left - o.left) < 0.6
            or abs(a.right - o.right) < 0.6
            or abs(a.left + a.right - o.left - o.right) < 1.2
            or abs(b.left + b.right - o.left - o.right) < 1.2
            for o in near
        )
        # A gap like a normal space can line up with one of them by chance.
        narrow = b.left - a.right < 0.35 * next(g.size for g in b.cells if g)
        if b.split or beside > narrow:
            yield current
            current = list(b.cells)
        else:
            current += [None, *b.cells]
    yield current


def _line(
    cells: list[Glyph | None], mostly_rtl: bool, lefts: list[float], rights: list[float]
) -> Line:
    letters = [g for g in cells if g is not None]
    kinds = "".join(_kind(g.text) if g else "o" for g in cells)
    right, left = kinds.count("R"), kinds.count("L")
    rtl = right > 0 and (mostly_rtl or right > left)
    if right and left:
        # Lines of one direction start at the same edge.
        start, end = min(g.left for g in letters), max(g.right for g in letters)
        aligned = _near(rights, end) - _near(lefts, start)
        words = re.sub("[^LR]", "", kinds)
        rtl = (
            aligned > 0 if aligned else rtl and not (left > right and words[0] == words[-1] == "L")
        )
    ordered = [cells[n] for n in _reading_order(kinds, rtl)]
    size = sorted(g.size for g in letters)[len(letters) // 2]
    main = next(g for g in letters if g.size == size)
    spans: list[Span] = []
    for g in ordered:
        if g is None:
            spans[-1].text += " "
            continue
        last = spans[-1] if spans else None
        if rtl:
            if last:
                last.text += g.text
            else:
                spans.append(Span(g.text, main.y, size))
        elif last and last.style == g.style and last.size == g.size and abs(last.y - g.y) < 0.5:
            last.text += g.text
        else:
            spans.append(Span(g.text, g.y, g.size, g.style))
    _check_letters(spans)
    if right:
        text = _as_typed("".join(s.text for s in spans), rtl)
        for span in spans:
            span.text, text = text[: len(span.text)], text[len(span.text) :]
    word: list[Glyph] = []
    for g in ordered:
        if g is None:
            break
        word.append(g)
    return Line(
        min(g.left for g in letters),
        max(g.right for g in letters),
        main.y,
        size,
        spans,
        rtl,
        max(g.right for g in word) - min(g.left for g in word),
    )


def _kind(text: str) -> str:
    return "(" if text in "([{" else ")" if text in ")]}" else direction(text)


def _near(edges: list[float], edge: float) -> int:
    return bisect_right(edges, edge + 1) - bisect_left(edges, edge - 1)


def _as_typed(seen: str, rtl: bool) -> str:
    """Turn brackets from their look into characters. Text from right to left mirrors them."""
    if not re.search(f"[{re.escape(_LEFT + _RIGHT)}]", seen):
        return seen
    base = TextDirection.RTL if rtl else TextDirection.LTR
    results = []
    for typed in (seen, seen.translate(_MIRROR)):
        for _ in range(3):  # the direction can depend on how the brackets pair up
            before, typed = typed, _mirrored(seen, typed, base)
            if typed == before:
                break
        results.append(typed)
    return min(results, key=_unpaired)


def _mirrored(seen: str, typed: str, base: TextDirection) -> str:
    parts = []
    n = 0
    for part, way in BidiParagraph(typed, base).get_bidi_fragments():
        piece = seen[n : n + len(part)]
        n += len(part)
        parts.append(piece.translate(_MIRROR) if way == TextDirection.RTL else piece)
    return "".join(parts)


def _unpaired(text: str) -> int:
    opened = wrong = 0
    for ch in text:
        if ch in "([{":
            opened += 1
        elif ch in ")]}":
            wrong += not opened
            opened = max(opened - 1, 0)
    return opened + wrong


def _check_letters(spans: list[Span]) -> None:
    text = "".join(s.text for s in spans)
    if _UNREADABLE in text:
        # A lone symbol is decoration. Inside a word it could be part of a value.
        if re.search(rf"\w{_UNREADABLE}|{_UNREADABLE}\w", text) or text.count(_UNREADABLE) > 20:
            raise DocumentError("ambiguous_text")
        for span in spans:
            span.text = span.text.replace(_UNREADABLE, "•")
    if re.search(r"[\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff]", text):
        raise DocumentError(
            "ambiguous_text", "Text in this script cannot be read reliably from a PDF."
        )


def _reading_order(kinds: str, rtl: bool) -> list[int]:
    """Turn positions from left to right into reading order.

    In an Arabic line reading starts at the right, while Latin words and numbers inside it
    keep their own direction. In an English line only an Arabic phrase is turned around.
    """

    def numbers(start: int, end: int) -> list[int]:
        order: list[int] = []
        for m in reversed(list(re.finditer(r"N(?:s?N)*|.", kinds[start:end]))):
            order += range(start + m.start(), start + m.end())
        return order

    order: list[int] = []
    if not rtl:
        done = 0
        for m in re.finditer(r"R(?:[^L]*R)?", kinds):
            start, end = _with_bracket(kinds, *m.span())
            order += [*range(done, start), *numbers(start, end)]
            done = end
        return order + list(range(done, len(kinds)))
    done = len(kinds)
    for m in reversed(list(re.finditer(r"[LN](?:[^R]*[LN])?", kinds))):
        if "L" in m.group():
            start, end = _with_bracket(kinds, *m.span())
            order += [*numbers(end, done), *range(start, end)]
            done = start
    return order + numbers(0, done)


def _with_bracket(kinds: str, start: int, end: int) -> tuple[int, int]:
    """Add the bracket at the edge of a phrase if its partner is inside, as in "Unit (ICU)"."""
    opened = kinds.count("(", start, end) - kinds.count(")", start, end)
    if opened == 1 and kinds[end : end + 1] == ")":
        end += 1
    elif opened == -1 and start and kinds[start - 1] == "(":
        start -= 1
    return start, end
