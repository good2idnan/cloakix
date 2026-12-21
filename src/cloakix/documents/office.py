"""Export clean value copies. Never copy a source ZIP part into a result."""

from __future__ import annotations

import re
from io import BytesIO
from typing import Any
from zipfile import ZipFile

from defusedxml import ElementTree as xml
from docx import Document
from openpyxl import Workbook, load_workbook

from ._core import DocumentError, Run

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_LIMIT = 100_000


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


def _excel(data: bytes, run: Run) -> bytes:
    source = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    out = Workbook()
    out.remove(out.active)
    out.properties.creator = "Cloakix"
    budget = _LIMIT
    try:
        if not source.worksheets or len(source.worksheets) > 64:
            raise DocumentError("unsupported_layout")
        for number, sheet in enumerate(source.worksheets, start=1):
            run.check()
            rows, columns = sheet.max_row, sheet.max_column
            if not rows or not columns or rows * columns > budget:
                raise DocumentError("document_limit")
            budget -= rows * columns
            target = out.create_sheet(f"Sheet{number}")
            target.sheet_state = sheet.sheet_state
            for row in sheet.iter_rows():
                run.check()
                run.result.records += 1
                for cell in row:
                    value = cell.value
                    if value is None:
                        continue
                    if cell.data_type in ("f", "e"):
                        # Discard both formula code and any cached result.
                        value = run.apply("formula", "redact")
                    elif isinstance(value, str):
                        value = run.apply(value)
                    elif not isinstance(value, bool):
                        checked = run.apply(str(value))
                        if checked != str(value):
                            value = checked
                    if isinstance(value, str) and len(value) > 32767:
                        raise DocumentError("cell_limit")
                    dest = target.cell(cell.row, cell.column, value)
                    if isinstance(value, str):
                        # Text starting with an equals sign must stay literal text.
                        dest.data_type = "s"
        output = BytesIO()
        out.save(output)
        return output.getvalue()
    finally:
        source.close()
        out.close()


def _paragraph(element: Any, run: Run) -> str:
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
        return run.apply("field", "redact")
    parts: list[str] = []

    def collect(node: Any) -> None:
        if node.tag in {_W + "del", _W + "moveFrom"}:
            return
        if node.tag == _W + "r" and node.find(_W + "rPr/" + _W + "vanish") is not None:
            return
        if node.tag == _W + "t":
            parts.append(node.text or "")
        elif node.tag == _W + "tab":
            parts.append("\t")
        elif node.tag in {_W + "br", _W + "cr"}:
            parts.append("\n")
        for child in node:
            collect(child)

    collect(element)
    return run.apply("".join(parts))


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
            doc.add_paragraph(_paragraph(node, run))
        elif node.tag == _W + "tbl":
            rows = [r.findall(_W + "tc") for r in node.findall(_W + "tr")]
            if not rows or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
                raise DocumentError("unsupported_layout")
            if len(rows) * len(rows[0]) > 5000 or any(
                e.tag in {_W + "vMerge", _W + "gridSpan"} for e in node.iter()
            ):
                raise DocumentError("unsupported_layout")
            table = doc.add_table(rows=len(rows), cols=len(rows[0]))
            for source_row, target_row in zip(rows, table.rows, strict=True):
                for cell, dest in zip(source_row, target_row.cells, strict=True):
                    if cell.find(_W + "tbl") is not None:
                        raise DocumentError("unsupported_layout")
                    dest.text = "\n".join(_paragraph(p, run) for p in cell.findall(_W + "p"))
        elif node.tag not in {_W + "sectPr", _W + "del", _W + "moveFrom"}:
            raise DocumentError("unsupported_layout")

    for area in ("header", "footer"):
        files = [n for n in archive.namelist() if re.fullmatch(rf"word/{area}\d+\.xml", n)]
        if len(files) > 1:
            raise DocumentError("unsupported_layout")
        if files:
            content = xml.fromstring(archive.read(files[0]), forbid_dtd=True)
            target = getattr(section, area)
            target.paragraphs[0].text = "\n".join(
                _paragraph(p, run) for p in content.iter(_W + "p")
            )
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def convert_office(data: bytes, run: Run, kind: str) -> bytes:
    with ZipFile(BytesIO(data)) as archive:
        _inspect(archive, run)
        return _excel(data, run) if kind == ".xlsx" else _word(archive, run)
