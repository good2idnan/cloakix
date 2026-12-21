"""Export clean value copies. Never copy a source ZIP part into a result."""

from __future__ import annotations

import re
import warnings
from collections.abc import Iterator
from io import BytesIO
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from defusedxml import ElementTree as xml
from docx import Document
from docx.shared import Pt, RGBColor
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.styles.numbers import BUILTIN_FORMATS
from openpyxl.utils import get_column_letter

from ._core import DocumentError, Run

# openpyxl warnings can quote cell values and property names. Keep them out of logs unless
# the application configured its own warning filters.
warnings.filterwarnings("ignore", category=UserWarning, module=r"openpyxl\.", append=True)

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_LIMIT = 100_000
# Cell text per workbook, counting every repeat of a shared string.
_TEXT_LIMIT = 64 * 1024 * 1024
_CHUNK = 64 * 1024


def _unpack(data: bytes, run: Run) -> bytes:
    """Copy each part into a new stored archive, reading at most its declared size.

    Office files use only stored or deflated parts. Python decompresses other methods, such
    as bzip2 and LZMA, without an output limit, so a few hundred bytes could expand to
    gigabytes. Chunked reads keep deflate bounded too. Later readers see only this copy.
    """
    output = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(output, "w", ZIP_STORED) as clean:
        parts = source.infolist()
        if len(parts) > 1024 or sum(p.file_size for p in parts) > 32 * 1024 * 1024:
            raise DocumentError("document_limit")
        names = set()
        for part in parts:
            run.check()
            name = part.filename.lower()
            if (
                name in names
                or part.flag_bits & 1
                or part.file_size > 8 * 1024 * 1024
                or part.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            ):
                raise DocumentError("invalid_archive")
            names.add(name)
            if part.is_dir():
                continue
            content = bytearray()
            with source.open(part) as stream:
                while chunk := stream.read(_CHUNK):
                    content += chunk
            clean.writestr(ZipInfo(part.filename), bytes(content))
    return output.getvalue()


def _on(flag: Any) -> bool:
    """Read a WordprocessingML on/off property. A missing value means on."""
    return flag is not None and flag.get(_W + "val", "true").lower() not in ("false", "0", "off")


def _paragraphs(node: Any) -> Iterator[Any]:
    """Yield the outermost paragraphs. _paragraph() reads nested content exactly once."""
    for child in node:
        if child.tag == _W + "p":
            yield child
        else:
            yield from _paragraphs(child)


def _inspect(archive: ZipFile, run: Run) -> None:
    parts = archive.infolist()
    if len(parts) > 1024 or sum(p.file_size for p in parts) > 32 * 1024 * 1024:
        raise DocumentError("document_limit")
    names = set()
    for part in parts:
        run.check()
        name = part.filename.lower()
        if name in names or part.flag_bits & 1 or part.file_size > 8 * 1024 * 1024:
            raise DocumentError("invalid_archive")
        names.add(name)
        if (
            name.endswith((".bin", ".emf", ".wmf"))
            or (name.startswith(("xl/drawings/", "xl/charts/")) and not name.endswith(".vml"))
            or any(s in name for s in ("/media/", "/embeddings/", "/activex/", "/externallinks/"))
        ):
            raise DocumentError("unsupported_object")
        if name.endswith((".xml", ".rels", ".vml")):
            # Disallow DTDs and entities before handing a package to any other reader.
            root = xml.fromstring(archive.read(part), forbid_dtd=True)
            if len(list(root.iter())) > 400_000:
                raise DocumentError("document_limit")
            if name.startswith("word/") and any(
                node.tag in {_W + "object", _W + "drawing", _W + "pict", _W + "altChunk"}
                for node in root.iter()
            ):
                raise DocumentError("unsupported_object")
            if name.startswith("xl/worksheets/"):
                # Readers skip rows stored out of order. Refuse them instead of losing data.
                last = 0
                for row in root.iterfind("{*}sheetData/{*}row"):
                    index = row.get("r")
                    number = last + 1 if index is None else int(index)
                    if number <= last:
                        raise DocumentError("unsupported_layout")
                    last = number


def _dimensions(archive: ZipFile, sheet: Any, target: Any, rows: int) -> None:
    # Only bounded numeric dimensions. Never import print headers, names or links.
    root = xml.fromstring(archive.read(sheet._worksheet_path), forbid_dtd=True)
    remaining = 16384
    for col in root.findall("{*}cols/{*}col"):
        start, end = int(col.get("min")), int(col.get("max"))
        remaining -= end - start + 1
        if remaining < 0 or not 1 <= start <= end <= 16384:
            raise DocumentError("document_limit")
        if "width" in col.attrib:
            for i in range(start, end + 1):
                target.column_dimensions[get_column_letter(i)].width = max(
                    1, min(255, float(col.get("width")))
                )
    for row in root.findall("{*}sheetData/{*}row"):
        if "ht" in row.attrib and 1 <= int(row.get("r")) <= rows:
            target.row_dimensions[int(row.get("r"))].height = max(1, min(409, float(row.get("ht"))))


def _style(cell: Any, dest: Any) -> None:
    # Custom number formats can include literal personal data.
    if cell.number_format in BUILTIN_FORMATS.values():
        dest.number_format = cell.number_format
    font = cell.font
    if font:
        color = font.color
        dest.font = Font(
            bold=font.bold,
            italic=font.italic,
            underline=font.underline,
            size=font.sz,
            color=color.rgb if color and color.type == "rgb" else None,
        )
    align = cell.alignment
    if align:
        dest.alignment = Alignment(
            horizontal=align.horizontal, vertical=align.vertical, wrap_text=align.wrap_text
        )
    fill = cell.fill
    if fill and getattr(fill, "patternType", None) == "solid" and fill.fgColor.type == "rgb":
        dest.fill = PatternFill("solid", fgColor=fill.fgColor.rgb)


def _excel(data: bytes, run: Run, archive: ZipFile) -> bytes:
    source = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    out = Workbook()
    out.remove(out.active)
    out.properties.creator = "Cloakix"
    budget, text = _LIMIT, _TEXT_LIMIT
    # Many cells can share one string. Scan each distinct value once.
    run.memo = {}
    try:
        if not source.worksheets or len(source.worksheets) > 64:
            raise DocumentError("unsupported_layout")
        for number, sheet in enumerate(source.worksheets, start=1):
            run.check()
            # The stored <dimension> can under-report the used range and hide rows from the
            # reader. Read every row and enforce the cell budget while reading.
            sheet.reset_dimensions()
            target = out.create_sheet(f"Sheet{number}")
            target.sheet_state = sheet.sheet_state
            rows = columns = 0
            for row in sheet.iter_rows():
                run.check()
                run.result.records += 1
                for cell in row:
                    value = cell.value
                    if value is None:
                        continue
                    rows, columns = max(rows, cell.row), max(columns, cell.column)
                    if rows * columns > budget:
                        raise DocumentError("document_limit")
                    if cell.data_type in ("f", "e"):
                        # Discard both formula code and any cached result.
                        value = run.apply("formula", "redact")
                    elif isinstance(value, str):
                        value = run.apply(value)
                    elif not isinstance(value, bool):
                        checked = run.apply(str(value))
                        if checked != str(value):
                            value = checked
                    if isinstance(value, str):
                        if len(value) > 32767:
                            raise DocumentError("cell_limit")
                        # One small shared string can fill every cell. Bound the expansion.
                        text -= len(value)
                        if text < 0:
                            raise DocumentError("document_limit")
                    dest = target.cell(cell.row, cell.column, value)
                    if run.preserve_formatting and cell.has_style:
                        _style(cell, dest)
                    if isinstance(value, str):
                        # Text starting with an equals sign must stay literal text.
                        dest.data_type = "s"
            budget -= rows * columns
            if run.preserve_formatting:
                _dimensions(archive, sheet, target, rows)
        output = BytesIO()
        out.save(output)
        return output.getvalue()
    finally:
        run.memo = None  # Retain no per-value mapping after the file.
        source.close()
        out.close()


def _format_word(source: Any, target: Any) -> None:
    if source is None:
        return
    for key, attr in (("b", "bold"), ("i", "italic"), ("u", "underline")):
        item = source.find(_W + key)
        if item is not None:
            setattr(target, attr, item.get(_W + "val") not in ("false", "none", "off", "0"))
    size = source.find(_W + "sz")
    if size is not None and size.get(_W + "val", "").isdigit():
        target.font.size = Pt(max(1, min(200, int(size.get(_W + "val")) / 2)))
    color = source.find(_W + "color")
    if color is not None and re.fullmatch("[0-9a-fA-F]{6}", color.get(_W + "val", "")):
        target.font.color.rgb = RGBColor.from_string(color.get(_W + "val"))


def _paragraph(element: Any, run: Run, target: Any) -> None:
    # Join split runs before scanning. Removed revisions and field instructions
    # are never copied. A field with a cached display value is removed in full.
    run.check()
    run.result.records += 1
    depth = 0
    for field in element.iter(_W + "fldChar"):
        kind = field.get(_W + "fldCharType")
        if kind == "begin":
            depth += 1
        elif kind == "end":
            depth -= 1
        if depth < 0:
            raise DocumentError("unsupported_layout")
    if depth:
        # A multi-paragraph field could otherwise expose its cached value.
        raise DocumentError("unsupported_layout")
    if any(
        node.tag in {_W + "fldChar", _W + "fldSimple", _W + "instrText"} for node in element.iter()
    ):
        target.text = run.apply("field", "redact")
        return
    parts: list[tuple[str, Any]] = []

    def collect(node: Any, style: Any = None) -> None:
        if node.tag in {_W + "del", _W + "moveFrom"}:
            return
        if node.tag == _W + "r" and _on(node.find(_W + "rPr/" + _W + "vanish")):
            return
        if node.tag == _W + "r":
            style = node.find(_W + "rPr")
        if node.tag == _W + "t":
            parts.append((node.text or "", style))
        elif node.tag == _W + "tab":
            parts.append(("\t", style))
        elif node.tag in {_W + "br", _W + "cr"}:
            parts.append(("\n", style))
        for child in node:
            collect(child, style)

    collect(element)
    safe = run.apply("".join(text for text, _ in parts))
    if not run.preserve_formatting:
        target.text = safe
        return
    style = element.find(_W + "pPr/" + _W + "pStyle")
    if style is not None:
        name = style.get(_W + "val", "")
        if name in ("Title", "Subtitle") or re.fullmatch("Heading[1-9]", name):
            target.style = name.replace("Heading", "Heading ")
    alignment = element.find(_W + "pPr/" + _W + "jc")
    if alignment is not None:
        target.alignment = {"left": 0, "center": 1, "right": 2, "both": 3}.get(
            alignment.get(_W + "val")
        )
    # An identifier can span styles. Emit its replacement once at the first run.
    edits = iter(run.edits)
    edit = next(edits, None)
    offset = cursor = 0
    for text, props in parts:
        end = offset + len(text)
        chunk = ""
        while edit and edit[0] < end:
            start, cursor_end, replacement = edit
            chunk += text[cursor - offset : start - offset] + replacement
            cursor = cursor_end
            edit = next(edits, None)
        if cursor < end:
            chunk += text[cursor - offset :]
            cursor = end
        if chunk:
            _format_word(props, target.add_run(chunk))
        offset = end
    if target.text != safe:
        raise DocumentError("output_mismatch")


def _word(archive: ZipFile, run: Run) -> bytes:
    root = xml.fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    body = root.find(_W + "body")
    if body is None or len(list(body.iter(_W + "sectPr"))) > 1:
        raise DocumentError("unsupported_layout")
    doc = Document()
    doc.core_properties.author = "Cloakix"
    doc.core_properties.comments = ""
    section = doc.sections[0]

    for node in body:
        run.check()
        if node.tag == _W + "p":
            _paragraph(node, run, doc.add_paragraph())
        elif node.tag == _W + "tbl":
            # Rows and cells removed with tracked changes are hidden in Word. Skip them.
            source_rows = node.findall(_W + "tr")
            rows = [
                [c for c in r.findall(_W + "tc") if c.find(f"{_W}tcPr/{_W}cellDel") is None]
                for r in source_rows
                if r.find(f"{_W}trPr/{_W}del") is None
            ]
            if source_rows and not rows:
                continue
            if not rows or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
                raise DocumentError("unsupported_layout")
            if len(rows) * len(rows[0]) > 5000 or any(
                e.tag in {_W + "vMerge", _W + "gridSpan"} for e in node.iter()
            ):
                raise DocumentError("unsupported_layout")
            table = doc.add_table(rows=len(rows), cols=len(rows[0]))
            if run.preserve_formatting:
                table.style = "Table Grid"
            for source_row, target_row in zip(rows, table.rows, strict=True):
                for cell, dest in zip(source_row, target_row.cells, strict=True):
                    if cell.find(_W + "tbl") is not None:
                        raise DocumentError("unsupported_layout")
                    for i, p in enumerate(cell.findall(_W + "p")):
                        _paragraph(p, run, dest.add_paragraph() if i else dest.paragraphs[0])
        elif node.tag not in {_W + "sectPr", _W + "del", _W + "moveFrom"}:
            raise DocumentError("unsupported_layout")

    for area in ("header", "footer"):
        files = [n for n in archive.namelist() if re.fullmatch(rf"word/{area}\d+\.xml", n)]
        if len(files) > 1:
            raise DocumentError("unsupported_layout")
        if files:
            content = xml.fromstring(archive.read(files[0]), forbid_dtd=True)
            target = getattr(section, area)
            for i, p in enumerate(_paragraphs(content)):
                _paragraph(p, run, target.add_paragraph() if i else target.paragraphs[0])
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def convert_office(data: bytes, run: Run, kind: str) -> bytes:
    clean = _unpack(data, run)
    with ZipFile(BytesIO(clean)) as archive:
        _inspect(archive, run)
        return _excel(clean, run, archive) if kind == ".xlsx" else _word(archive, run)
