"""Rebuild a Word file from the text that Word shows. No source part is copied."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any
from zipfile import ZipFile

from defusedxml import ElementTree as xml
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_DIRECTION
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor, Twips
from docx.table import _Cell

from ._core import DocumentError, Run, splice
from .labels import heads_people, is_name_label, labelled_names

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_ARABIC = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")

# Wrappers whose content is shown. Tracked insertions become ordinary text.
_OPEN = {_W + n for n in ("sdt", "sdtContent", "customXml", "smartTag", "ins", "moveTo")}
_GONE = {_W + n for n in ("del", "moveFrom")}
_PICTURES = {_W + n for n in ("drawing", "pict", "object")}
# Signs that a drawing shows something. A plain line or box does not.
_SHOWN = {"blip", "imagedata", "chart", "relIds", "textpath", "OLEObject", "contentPart"}
# Page numbers are created again. The other fields here show text of the document itself.
_LIVE = {"PAGE", "NUMPAGES", "SECTIONPAGES"}
_SCANNED = re.compile(
    r"\s*(HYPERLINK|TO[CA]|INDEX|(PAGE|NOTE|STYLE)?REF|SEQ|SECTION|SYMBOL|EQ|LISTNUM|AUTONUM"
    r"|ADVANCE|QUOTE|CITATION|BIBLIOGRAPHY|(CREATE|SAVE|PRINT)?DATE|TIME|REVNUM|=)(\s|\\|\d|$)",
    re.IGNORECASE,
)
_SYMBOLS = {"F0FE": "☒", "F0A8": "☐", "F06F": "☐", "F0FC": "✓", "F0FB": "✗", "F0E0": "→"}
_AREAS = {
    "default": ("header", "footer"),
    "first": ("first_page_header", "first_page_footer"),
    "even": ("even_page_header", "even_page_footer"),
}
_SIDES = {"left": 0, "start": 0, "center": 1, "right": 2, "end": 2, "both": 3}
_AFTER_BIDI = (
    "w:adjustRightInd",
    "w:snapToGrid",
    "w:spacing",
    "w:ind",
    "w:jc",
    "w:rPr",
    "w:sectPr",
)
_LIMIT = 400_000  # elements to copy, counting a header each time it is used
_CELLS = 100_000


@dataclass
class _Part:
    """A piece of a paragraph. ``show`` is written instead of ``text``, which is scanned."""

    text: str
    style: Any = None
    show: str = ""
    code: str = ""  # a live field, or a page break


@dataclass
class _Field:
    start: int
    code: str = ""
    result: bool = False  # past the instruction, in the text that Word shows

    @property
    def name(self) -> str:
        return (self.code.split() or [""])[0].upper()

    @property
    def private(self) -> bool:
        """A form or mail merge value. It is personal more often than not."""
        return self.name not in _LIVE and not _SCANNED.match(self.code)


@dataclass
class _Story:
    """Text that is read as one: the body, a header or a note."""

    fields: list[_Field] = field(default_factory=list)
    boxes: list[Any] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)  # what the text here is, such as "Name"
    above: str = ""  # the one of them in the line above


def _on(flag: Any) -> bool:
    """Read a WordprocessingML on/off property. A missing value means on."""
    return flag is not None and flag.get(_W + "val", "true").lower() not in ("false", "0", "off")


def _number(node: Any, name: str, low: int, high: int) -> int | None:
    value = node.get(_W + name, "") if node is not None else ""
    return max(low, min(high, int(value))) if re.fullmatch(r"-?\d{1,7}", value) else None


def _relations(archive: ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """Map the relationship ids of a part to (type, part name)."""
    folder, name = posixpath.split(part)
    path = f"{folder}/_rels/{name}.rels".lstrip("/")
    if path not in archive.namelist():
        return {}
    found = {}
    for item in xml.fromstring(archive.read(path), forbid_dtd=True):
        if item.get("TargetMode") != "External":
            target = posixpath.normpath(posixpath.join("/", folder, item.get("Target", "")))
            found[item.get("Id", "")] = (item.get("Type", "").rsplit("/", 1)[-1], target[1:])
    return found


class _Copy:
    def __init__(self, archive: ZipFile, run: Run) -> None:
        self.archive = archive
        self.run = run
        self.doc = Document()
        self.doc.core_properties.author = "Cloakix"
        self.doc.core_properties.comments = ""
        self.main = next(
            (n for kind, n in _relations(archive, "").values() if kind == "officeDocument"),
            "word/document.xml",
        )
        self.related = _relations(archive, self.main)
        self.budget, self.cells = _LIMIT, _CELLS
        self.story = _Story()
        self.notes: list[Any] = []
        self.sources = {kind: self.notes_of(kind) for kind in ("footnote", "endnote")}
        settings = self.part("settings")
        self.even = settings is not None and _on(settings.find(_W + "evenAndOddHeaders"))
        self.areas: dict[tuple[str, int], str] = {}  # the header or footer now in use
        self.written: dict[tuple[str, int], str] = {}

    def load(self, name: str) -> Any:
        root = xml.fromstring(self.archive.read(name), forbid_dtd=True)
        self.budget -= sum(1 for _ in root.iter())
        if self.budget < 0:
            raise DocumentError("document_limit")
        return root

    def part(self, kind: str) -> Any:
        name = next((n for k, n in self.related.values() if k == kind), None)
        return self.load(name) if name in self.archive.namelist() else None

    def notes_of(self, kind: str) -> dict[str, Any]:
        root = self.part(kind + "s")
        return {} if root is None else {n.get(_W + "id"): n for n in root.iter(_W + kind)}

    # Reading

    def blocks(self, node: Any) -> Iterator[Any]:
        """Yield paragraphs, tables and section ends, also from inside content controls."""
        for child in node:
            if child.tag in (_W + "p", _W + "tbl"):
                yield child
            elif child.tag in _OPEN:
                yield from self.blocks(child)
            elif child.tag not in _GONE and any(True for _ in child.iter(_W + "t")):
                raise DocumentError("unsupported_layout")

    def read(self, paragraph: Any) -> list[_Part]:
        parts: list[_Part] = []
        for entry in self.story.fields:
            entry.start = 0
        self._walk(paragraph, None, parts)
        # A value can go on in the next paragraph.
        started = [entry.start for entry in self.story.fields if entry.result and entry.private]
        if started and any(part.text.strip() or part.show for part in parts[min(started) :]):
            parts[min(started) :] = [self._redaction(None)]
        return parts

    def _walk(self, node: Any, style: Any, parts: list[_Part]) -> None:
        fields = self.story.fields
        tag = node.tag
        if tag in _GONE or tag in (_W + "pPr", _W + "rPr", _W + "sdtPr"):
            return
        if tag == _W + "r":
            style = node.find(_W + "rPr")
            if style is not None and _on(style.find(_W + "vanish")):
                for mark in node.iter(_W + "fldChar"):
                    self._field(mark, style, parts)
                return
        elif tag == _W + "fldChar":
            self._field(node, style, parts)
            return
        elif tag == _W + "fldSimple":
            fields.append(_Field(len(parts), node.get(_W + "instr", ""), True))
            for child in node:
                self._walk(child, style, parts)
            self._finish(fields.pop(), style, parts)
            return
        elif tag == _W + "instrText":
            if fields and not fields[-1].result:
                fields[-1].code += node.text or ""
            return
        elif tag == _MC + "AlternateContent":
            # Newer and older versions of the same drawing. Read one of them.
            choice = node.find(_MC + "Choice")
            node = choice if choice is not None else node.find(_MC + "Fallback")
            for child in node if node is not None else ():
                self._walk(child, style, parts)
            return
        if not all(entry.result for entry in fields):
            pass  # part of a field instruction, which Word does not show
        elif tag in (_W + "t", _MATH + "t"):
            parts.append(_Part(node.text or "", style))
        elif tag in (_W + "tab", _W + "ptab"):
            parts.append(_Part("\t", style))
        elif tag in (_W + "br", _W + "cr"):
            page = node.get(_W + "type") == "page"
            parts.append(_Part("\n", style, code="BREAK" if page else ""))
        elif tag == _W + "noBreakHyphen":
            parts.append(_Part("-", style))
        elif tag == _W + "sym":
            parts.append(_Part(_SYMBOLS.get(node.get(_W + "char", "").upper(), "•"), style))
        elif tag in (_W + "footnoteReference", _W + "endnoteReference"):
            note = self.sources[tag[len(_W) :].removesuffix("Reference")].get(node.get(_W + "id"))
            if note is not None:
                self.notes.append(note)
                parts.append(_Part("", style, f"[{len(self.notes)}]"))
        elif tag in _PICTURES:
            boxes = list(self._boxes(node))
            self.story.boxes += boxes
            if not boxes and any(n.tag.rsplit("}", 1)[-1] in _SHOWN for n in node.iter()):
                parts.append(_Part(" ", None, "[PICTURE REMOVED] "))
            return
        for child in node:
            self._walk(child, style, parts)

    def _boxes(self, node: Any) -> Iterator[Any]:
        for child in node:
            if child.tag == _W + "txbxContent":
                yield child
            else:
                yield from self._boxes(child)

    def _field(self, mark: Any, style: Any, parts: list[_Part]) -> None:
        fields = self.story.fields
        kind = mark.get(_W + "fldCharType")
        if kind == "begin":
            fields.append(_Field(len(parts)))
        elif kind == "separate" and fields:
            fields[-1].result = True
            fields[-1].start = len(parts)
        elif kind == "end" and fields:
            self._finish(fields.pop(), style, parts)

    def _finish(self, done: _Field, style: Any, parts: list[_Part]) -> None:
        """Keep the shown text of a field, or replace it."""
        if not done.result or not all(entry.result for entry in self.story.fields):
            return
        shown = parts[done.start :]
        if done.name in _LIVE:
            text = "".join(p.text for p in shown)
            parts[done.start :] = [
                _Part(text or "1", shown[0].style if shown else style, code=done.name)
            ]
        elif done.private:
            parts[done.start :] = [self._redaction(style)]

    def _redaction(self, style: Any) -> _Part:
        return _Part("\n", style, self.run.apply("field", "redact"))

    # Writing

    def fill(self, source: Any, target: Any, spare: Any = None, mark: str = "") -> None:
        """Copy paragraphs and tables into the body, a cell, a header or a footer."""
        style = spare.style if spare is not None else None
        for block in self.blocks(source):
            self.run.check()
            if block.tag == _W + "tbl":
                if spare is not None:
                    spare._p.getparent().remove(spare._p)
                    spare = None
                self.table(block, target)
                continue
            place = spare if spare is not None else target.add_paragraph(style=style)
            spare = None
            parts = self.read(block)
            if mark:
                space = "" if parts and parts[0].text[:1].isspace() else " "
                parts.insert(0, _Part("", None, mark + space))
                mark = ""
            boxes, self.story.boxes = self.story.boxes, []
            self.paragraph(block, parts, place)
            for box in boxes:  # after the paragraph that holds it
                self.fill(box, target)
            end = block.find(f"{_W}pPr/{_W}sectPr")
            if end is not None and target is self.doc:
                self.section(end)
                self.doc.add_section()
                extra = self.doc.element.body.p_lst[-1]  # an empty line that holds the break
                if extra.getprevious() is place._p:
                    place._p.set_sectPr(extra.pPr.sectPr)
                    extra.getparent().remove(extra)
        if target is not self.doc and target._element[-1].tag == qn("w:tbl"):
            target.add_paragraph(style=style)  # Word needs one after a table

    def tell(self, source: Any, target: Any, spare: Any = None, mark: str = "") -> None:
        """Copy a text of its own. A field in it must also end in it."""
        before, self.story = self.story, _Story()
        self.fill(source, target, spare, mark)
        if self.story.fields:
            raise DocumentError("unsupported_layout", "A field in it is damaged.")
        self.story = before

    def paragraph(self, source: Any, parts: list[_Part], target: Any) -> None:
        # Join split runs before scanning. Removed revisions and field instructions are not
        # in the parts.
        self.run.result.records += 1
        text = "".join(part.text for part in parts)
        story = self.story
        self.run.apply(text, more=lambda value: labelled_names(self.run, story.labels, value))
        if text.strip():  # a label can stand in the line above its value
            story.labels = [label for label in story.labels if label is not story.above]
            story.above = text if is_name_label(text) else ""
            if story.above:
                story.labels.insert(0, story.above)
        rtl = self.direction(source, text, target)
        plain = ""
        for part, chunk in zip(parts, splice([p.text for p in parts], self.run.edits), strict=True):
            if (part.show or part.code) and chunk == part.text:
                if plain:
                    self.write(plain, None, target, rtl)
                    plain = ""
                self.special(part, target, rtl)
            elif not self.run.preserve_formatting:
                plain += chunk
            elif chunk:
                self.write(chunk, part.style, target, rtl and chunk != part.text)
        if plain:
            self.write(plain, None, target, rtl)

    def write(self, text: str, style: Any, target: Any, rtl: bool) -> Any:
        run = target.add_run(text)
        if style is not None and self.run.preserve_formatting:
            _format(style, run)
            rtl = rtl or _on(style.find(_W + "rtl"))
        if rtl or _ARABIC.search(text):
            _right_to_left(run)
        return run

    def special(self, part: _Part, target: Any, rtl: bool) -> None:
        if part.show:
            self.write(part.show, part.style, target, rtl)
        elif part.code == "BREAK":
            target.add_run().add_break(WD_BREAK.PAGE)
        else:
            run = self.write(part.text if part.text.isdigit() else "1", part.style, target, rtl)
            live = OxmlElement("w:fldSimple")
            live.set(qn("w:instr"), part.code)
            run._r.addprevious(live)
            live.append(run._r)

    def direction(self, source: Any, text: str, target: Any) -> bool:
        """Set the reading direction, and with formatting also the style and alignment."""
        given = source.find(f"{_W}pPr/{_W}bidi")
        arabic, latin = len(_ARABIC.findall(text)), len(re.findall("[A-Za-z]", text))
        rtl = _on(given) if given is not None else arabic > latin
        if self.run.preserve_formatting:
            name = source.find(f"{_W}pPr/{_W}pStyle")
            name = name.get(_W + "val", "") if name is not None else ""
            if name in ("Title", "Subtitle") or re.fullmatch("Heading[1-9]", name):
                target.style = name.replace("Heading", "Heading ")
            place = source.find(f"{_W}pPr/{_W}jc")
            side = place.get(_W + "val", "") if place is not None else ""
            if rtl and given is None:  # left and right swap in a right-to-left paragraph
                side = {"left": "right", "right": "left"}.get(side, side)
            target.alignment = _SIDES.get(side)
        if rtl:
            target._p.get_or_add_pPr().insert_element_before(OxmlElement("w:bidi"), *_AFTER_BIDI)
        return rtl

    def table(self, source: Any, target: Any) -> None:
        rows = []
        for row in self._inside(source, "tr"):
            # Rows and cells removed with tracked changes are hidden in Word. Skip them.
            if row.find(f"{_W}trPr/{_W}del") is None:
                cells = [
                    c for c in self._inside(row, "tc") if c.find(f"{_W}tcPr/{_W}cellDel") is None
                ]
                if cells:
                    rows.append((row, cells))
        if not rows:
            return
        count = sum(len(cells) for _, cells in rows)
        self.cells -= count
        if count > 5000 or self.cells < 0:
            raise DocumentError("document_limit", "A table has more than 5,000 cells.")
        widths = [
            _number(c, "w", 0, 31680) or 0 for c in source.findall(f"{_W}tblGrid/{_W}gridCol")
        ]
        spans = [
            [_number(c.find(f"{_W}tcPr/{_W}gridSpan"), "val", 1, 63) or 1 for c in cells]
            for _, cells in rows
        ]
        columns = min(max(len(widths), *(sum(s) for s in spans)), 63)
        inside = target is self.doc or isinstance(target, _Cell)
        table = target.add_table(0, columns, *(() if inside else (Twips(9360),)))
        if self.run.preserve_formatting:
            table.style = "Table Grid"
            for column, width in zip(table._tbl.tblGrid.gridCol_lst, widths, strict=False):
                column.w = Twips(width)
        if _on(source.find(f"{_W}tblPr/{_W}bidiVisual")):
            table.table_direction = WD_TABLE_DIRECTION.RTL
        texts = [[self._title(cell) for cell in cells] for _, cells in rows]
        heads: dict[int, str] = {}  # titles of columns with people
        story = self.story
        outside = [label for label in story.labels if label is not story.above]
        box = [story.above] if story.above else []  # a label can stand above its box
        story.above = ""
        for (row, cells), sizes, words in zip(rows, spans, texts, strict=True):
            self.run.check()
            new_row = table._tbl.add_tr()
            skipped = _number(row.find(f"{_W}trPr/{_W}gridBefore"), "val", 0, 62) or 0
            at = skipped
            if skipped:
                new_row.add_tc().get_or_add_tcPr().grid_span = skipped
            for n, (cell, span) in enumerate(zip(cells, sizes, strict=True)):
                beside = [*words[max(0, n - 1) : n], *words[n + 1 : n + 2]]
                story.labels = [text for text in beside if is_name_label(text)] + box
                story.above = ""
                box = []
                if heads.get(at):
                    story.labels.append(heads[at])
                if is_name_label(words[n]):
                    heads[at] = words[n] if heads_people(words[n], words) else ""
                new = new_row.add_tc()
                properties = new.get_or_add_tcPr()
                if self.run.preserve_formatting and any(widths[at : at + span]):
                    new.width = Twips(sum(widths[at : at + span]))
                at += span
                if span > 1:
                    properties.grid_span = span
                merged = cell.find(f"{_W}tcPr/{_W}vMerge")
                if merged is not None:
                    restart = merged.get(_W + "val") == "restart"
                    properties.vMerge_val = "restart" if restart else "continue"
                place = _Cell(new, table)
                self.fill(cell, place, place.paragraphs[0])
        story.labels = outside
        story.above = ""

    def _title(self, cell: Any) -> str:
        """Read a cell that is short enough to be a label."""
        text = ""
        for node in cell.iter():
            if node.tag == _W + "t":
                text += node.text or ""
            elif node.tag == _W + "p":
                text += "\n"
            if len(text) > 80:
                return ""
        return text.strip()

    def _inside(self, node: Any, name: str) -> Iterator[Any]:
        for child in node:
            if child.tag == _W + name:
                yield child
            elif child.tag in _OPEN:
                yield from self._inside(child, name)

    def section(self, source: Any) -> None:
        """Set up the last section. Without its own header it keeps the previous one."""
        target = self.doc.sections[-1]
        start = source.find(_W + "type")
        start = start.get(_W + "val") if start is not None else None
        target.start_type = {
            "continuous": WD_SECTION.CONTINUOUS,
            "evenPage": WD_SECTION.EVEN_PAGE,
            "oddPage": WD_SECTION.ODD_PAGE,
        }.get(start or "", WD_SECTION.NEW_PAGE)
        if self.run.preserve_formatting:
            _page(source, target)
        target.different_first_page_header_footer = _on(source.find(_W + "titlePg"))
        for n, kind in enumerate(("headerReference", "footerReference")):
            for item in source.findall(_W + kind):
                name = self.related.get(item.get(_REL + "id", ""), ("", ""))[1]
                self.areas[item.get(_W + "type", "default"), n] = name
        for (kind, n), name in self.areas.items():
            shown = {"first": target.different_first_page_header_footer, "even": self.even}
            if not shown.get(kind, True) or self.written.get((kind, n)) == name:
                continue
            self.written[kind, n] = name
            area = getattr(target, _AREAS[kind][n])
            area.is_linked_to_previous = False
            self.tell(self.load(name), area, area.paragraphs[0])

    def convert(self) -> bytes:
        body = self.load(self.main).find(_W + "body")
        if body is None:
            raise DocumentError("unsupported_layout", "Save it as a normal .docx file first.")
        self.doc.settings.odd_and_even_pages_header_footer = self.even
        self.tell(body, self.doc)
        for n, note in enumerate(self.notes, start=1):
            self.tell(note, self.doc, mark=f"[{n}]")
        last = body.find(_W + "sectPr")
        if last is not None:
            self.section(last)
        output = BytesIO()
        self.doc.save(output)
        return output.getvalue()


def _format(source: Any, target: Any) -> None:
    for key, attr in (("b", "bold"), ("i", "italic"), ("u", "underline")):
        item = source.find(_W + key)
        if item is not None:
            setattr(target, attr, item.get(_W + "val") not in ("false", "none", "off", "0"))
    raised = source.find(_W + "vertAlign")
    if raised is not None:
        target.font.superscript = raised.get(_W + "val") == "superscript" or None
        target.font.subscript = raised.get(_W + "val") == "subscript" or None
    size = _number(source.find(_W + "sz"), "val", 2, 400)
    if size is not None:
        target.font.size = Pt(size / 2)
    color = source.find(_W + "color")
    if color is not None and re.fullmatch("[0-9a-fA-F]{6}", color.get(_W + "val", "")):
        target.font.color.rgb = RGBColor.from_string(color.get(_W + "val"))


def _right_to_left(run: Any) -> None:
    font = run.font
    font.rtl = True
    # Word keeps the style of Arabic letters apart.
    font.cs_bold, font.cs_italic = run.bold, run.italic
    if font.size is not None:
        size = OxmlElement("w:szCs")
        size.set(qn("w:val"), str(round(font.size.pt * 2)))
        run._r.rPr.insert_element_before(size, "w:highlight", "w:u", "w:vertAlign", "w:rtl")


def _page(source: Any, target: Any) -> None:
    """Copy the paper size and margins, as numbers in a sane range."""
    paper, margins = source.find(_W + "pgSz"), source.find(_W + "pgMar")
    width, height = _number(paper, "w", 2000, 31680), _number(paper, "h", 2000, 31680)
    if width and height:
        target.page_width, target.page_height = Twips(width), Twips(height)
        target.orientation = WD_ORIENT.LANDSCAPE if width > height else WD_ORIENT.PORTRAIT
    for side in ("left", "right", "top", "bottom"):
        value = _number(margins, side, 0, 7200)
        if value is not None:
            setattr(target, side + "_margin", Twips(value))


def convert_word(archive: ZipFile, run: Run) -> bytes:
    return _Copy(archive, run).convert()
