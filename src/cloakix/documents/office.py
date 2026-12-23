"""Export clean value copies. Never copy a source ZIP part into a result."""

from __future__ import annotations

import warnings
from io import BytesIO
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from defusedxml import ElementTree as xml
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.styles.numbers import BUILTIN_FORMATS
from openpyxl.utils import get_column_letter

from ._core import DocumentError, Run
from .word import convert_word

# openpyxl warnings can quote cell values and property names. Keep them out of logs unless
# the application configured its own warning filters.
warnings.filterwarnings("ignore", category=UserWarning, module=r"openpyxl\.", append=True)

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_LIMIT = 100_000
# Cell text per workbook, counting every repeat of a shared string.
_TEXT_LIMIT = 64 * 1024 * 1024
_CHUNK = 64 * 1024
_OLD_OFFICE = bytes.fromhex("D0CF11E0A1B11AE1")


def _unpack(data: bytes, run: Run, *, text_only: bool = False) -> bytes:
    """Copy each part into a new stored archive, reading at most its declared size.

    With ``text_only`` pictures and other parts that are not XML are left out.
    Office files use only stored or deflated parts. Python decompresses other methods, such
    as bzip2 and LZMA, without an output limit, so a few hundred bytes could expand to
    gigabytes. Chunked reads keep deflate bounded too. Later readers see only this copy.
    """
    output = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(output, "w", ZIP_STORED) as clean:
        parts = source.infolist()
        if text_only:
            parts = [p for p in parts if p.filename.lower().endswith((".xml", ".rels"))]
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
            raise DocumentError(
                "unsupported_object",
                "It has pictures, charts, macros or printer settings."
                " Copy its cells to a new workbook.",
            )
        if name.endswith((".xml", ".rels", ".vml")):
            # Disallow DTDs and entities before handing a package to any other reader.
            root = xml.fromstring(archive.read(part), forbid_dtd=True)
            if len(list(root.iter())) > 400_000:
                raise DocumentError("document_limit")
            if any(node.tag in (_W + "altChunk", _W + "subDoc") for node in root.iter()):
                raise DocumentError(
                    "unsupported_object",
                    "It includes another document. Copy its text into this one.",
                )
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


def convert_office(data: bytes, run: Run, kind: str) -> bytes:
    if data.startswith(_OLD_OFFICE):
        locked = "EncryptedPackage".encode("utf-16-le") in data
        raise DocumentError(
            "invalid_document",
            "It has a password. Save a copy without one first."
            if locked
            else "It is an old Office file. Save it as .docx or .xlsx first.",
        )
    clean = _unpack(data, run, text_only=kind == ".docx")
    with ZipFile(BytesIO(clean)) as archive:
        _inspect(archive, run)
        return _excel(clean, run, archive) if kind == ".xlsx" else convert_word(archive, run)
