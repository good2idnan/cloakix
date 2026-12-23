"""Rebuild a PDF from its visible text. No source objects are copied."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from pypdf import PdfReader

from cloakix.normalize import fold

from ._core import DocumentError, Run
from .pdf_layout import PageWriter, page_text
from .pdf_text import LOCK, Box, Line, Page, Span, build_rows, direction, font_shapes, read_page
from .pdf_values import mask_rows

# pypdf and fpdf2 messages can quote raw document bytes, such as a malformed font map.
# Keep them out of logs unless the application configured these loggers itself.
for _name in ("pypdf", "fpdf", "fontTools"):
    if logging.getLogger(_name).level == logging.NOTSET:
        logging.getLogger(_name).setLevel(logging.CRITICAL)

# Decompressed drawing commands, per page and per document. Text pages use a few KB each.
_PAGE_LIMIT = 4 * 1024 * 1024
_CONTENT_LIMIT = 32 * 1024 * 1024
_PIXEL_LIMIT = 100_000_000  # per picture
_SIDE_LIMIT = 1700  # points, A2 paper
# Notes and links that are not part of the page itself. They are left out of the copy.
_DROPPED = {"/Link", "/Popup", "/Text", "/Highlight", "/Underline", "/Squiggly", "/StrikeOut"}
_PICTURE = "[PICTURE REMOVED]"
_SAME_LOOK = str.maketrans("یکڪھہۃەۀۂ", "يككهههههه")


@dataclass(frozen=True)
class PDFInventory:
    pages: int
    metadata_fields: int
    attachments: bool
    annotations: int
    images: int
    interactive: bool


def _inventory(reader: PdfReader) -> PDFInventory:
    if reader.is_encrypted:
        raise DocumentError("unsupported_pdf")
    if not 1 <= len(reader.pages) <= 50:
        raise DocumentError("page_limit")
    root = reader.root_object
    names = _entry(root, "/Names")
    images = annotations = 0
    page: Any
    for page in reader.pages:
        annotations += len(_entry(page, "/Annots"))
        images += sum(
            obj.get_object().get("/Subtype") == "/Image"
            for obj in _entry(_entry(page, "/Resources"), "/XObject").values()
        )
    return PDFInventory(
        len(reader.pages),
        len(reader.metadata or {}) + int("/Metadata" in root),
        "/EmbeddedFiles" in names or "/AF" in root,
        annotations,
        images,
        any(k in root for k in ("/AcroForm", "/OpenAction", "/AA", "/OCProperties"))
        or "/JavaScript" in names,
    )


def _refuse(reader: PdfReader, info: PDFInventory) -> None:
    """Stop at content that this module cannot read, with a reason the user can act on."""
    if info.attachments or any("/AF" in page for page in reader.pages):
        raise DocumentError("unsupported_object", "It has attached files. Remove them first.")
    root = reader.root_object
    opening = root.get("/OpenAction")
    opening = opening.get_object() if opening is not None else None
    script = isinstance(opening, dict) and opening.get("/S") in ("/JavaScript", "/Launch")
    if script or "/AA" in root or "/JavaScript" in _entry(root, "/Names"):
        raise DocumentError("unsupported_object", "It contains a script.")
    flat = " Print it to a new PDF first."
    form = _entry(root, "/AcroForm")
    fields = [field.get_object() for field in form.get("/Fields", [])]
    signed = all(field.get("/FT") == "/Sig" for field in fields)
    if "/XFA" in form or not signed:
        raise DocumentError("unsupported_object", "It has form fields." + flat)
    page: Any
    for page in reader.pages:
        if "/AA" in page:
            raise DocumentError("unsupported_object", "It contains a script.")
        for note in _entry(page, "/Annots"):
            kind = note.get_object().get("/Subtype")
            if kind not in _DROPPED and not (kind == "/Widget" and fields):
                raise DocumentError("unsupported_object", "It has added notes or stamps." + flat)


def inspect_pdf(source: str | Path) -> PDFInventory:
    """Return counts and flags without returning any original document text."""
    with Path(source).open("rb") as stream:
        data = stream.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024:
        raise DocumentError("document_limit")
    try:
        return _inventory(PdfReader(BytesIO(data), strict=True))
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("invalid_document") from None


def _entry(source: Any, name: str) -> Any:
    # pypdf resolves indirect references on indexing, unlike dict.get().
    if name in source:
        return source[name]
    return {}


def _tesseract() -> list[str]:
    # Never run a program from the current folder. Windows searches it before PATH by
    # default, so a tesseract.exe saved next to downloaded scans would run instead.
    # Only absolute PATH entries, the standard Windows location or CLOAKIX_TESSERACT count.
    configured = os.environ.get("CLOAKIX_TESSERACT")
    if configured:
        candidates = [Path(configured)]
    else:
        name = "tesseract.exe" if sys.platform == "win32" else "tesseract"
        folders = (f.strip('"') for f in os.environ.get("PATH", "").split(os.pathsep))
        candidates = [Path(f) / name for f in folders if f and os.path.isabs(f)]
        if sys.platform == "win32":
            candidates.append(Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"))
    exe = next(
        (str(c) for c in candidates if c.is_absolute() and c.is_file() and os.access(c, os.X_OK)),
        None,
    )
    if exe is None:
        raise DocumentError("tesseract_required")
    command = [exe]
    packs = Path(sys.prefix) / "share" / "tessdata"
    if "TESSDATA_PREFIX" not in os.environ and packs.is_dir():
        command += ["--tessdata-dir", str(packs)]
    return command


def installed_languages() -> list[str]:
    from . import OCR_LANGUAGES

    try:
        result = subprocess.run(
            [*_tesseract(), "--list-langs"], check=True, capture_output=True, timeout=5
        )
    except (DocumentError, OSError, subprocess.SubprocessError):
        return []
    available = result.stdout.decode("utf8", "replace").splitlines()
    return [code for code in OCR_LANGUAGES if code in available]


def _ocr(page: Any, language: str) -> list[list[Line]]:
    command = _tesseract()
    with LOCK:
        bitmap = page.render(scale=3)
        raw = BytesIO()
        try:
            with bitmap.to_pil() as image:
                image.save(raw, format="PNG")
        finally:
            bitmap.close()
    try:
        response = subprocess.run(
            [
                command[0],
                "stdin",
                "stdout",
                *command[1:],
                "-l",
                language,
                "--psm",
                "6",
                "-c",
                "tessedit_create_tsv=1",
            ],
            input=raw.getvalue(),
            capture_output=True,
            timeout=45,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise DocumentError("ocr_failed") from None
    # Keep line geometry only. Rebuild each page without the original bitmap.
    lines: dict[tuple[str, ...], Line] = {}
    for row in response.stdout.decode("utf-8").splitlines()[1:]:
        cols = row.split("\t", 11)
        if len(cols) != 12:
            raise DocumentError("ocr_failed")
        key = tuple(cols[1:5])
        x, y, width, height = (int(n) / 3 for n in cols[6:10])
        if cols[0] == "4":
            lines[key] = Line(x, x + width, y + height, height, [Span("", y + height, height)])
        if cols[0] == "5":
            word = cols[-1].replace("\u200f", "").replace("\u200e", "").strip()
            line = lines[key]
            if word:
                line.first = line.first or width
                line.spans[0].text = f"{line.text} {word}".strip()
    if not lines or not all(line.text for line in lines.values()):
        raise DocumentError("ocr_failed")
    for line in lines.values():
        kinds = [direction(letter) for letter in line.text]
        line.rtl = kinds.count("R") > kinds.count("L")
    return [[line] for line in lines.values()]


def _content_size(page: Any) -> int:
    """Measure the drawing commands of a page, counting shared parts each time they are used.

    A few KB can expand to gigabytes, so this runs with pypdf's bounded decoder first.
    """
    sizes: dict[int, int] = {}

    def measure(data: bytes, resources: Any, depth: int) -> int:
        total = len(data)
        objects = _entry(resources, "/XObject")
        if not objects:
            return total
        used = Counter(re.findall(rb"/([^\s/<>\[\]()]+)\s+Do\b", data))
        for name, item in objects.items():
            item = item.get_object()
            if item.get("/Subtype") == "/Image":
                if int(item.get("/Width", 0)) * int(item.get("/Height", 0)) > _PIXEL_LIMIT:
                    raise DocumentError("document_limit", "A picture in it is too large.")
            elif item.get("/Subtype") == "/Form":
                if depth > 8:
                    raise DocumentError("document_limit")
                if id(item) not in sizes:
                    sizes[id(item)] = measure(
                        item.get_data(), _entry(item, "/Resources"), depth + 1
                    )
                total += sizes[id(item)] * used.get(name[1:].encode(), 1)
        return total

    content = page.get_contents()
    data = content.get_data() if content is not None else b""
    return measure(data, _entry(page, "/Resources"), 0)


def _fonts(resources: Any, depth: int = 0) -> Iterator[Any]:
    for font in _entry(resources, "/Font").values():
        yield font.get_object()
    for item in _entry(resources, "/XObject").values():
        item = item.get_object()
        if item.get("/Subtype") == "/Form" and depth < 8:
            yield from _fonts(_entry(item, "/Resources"), depth + 1)


def _shapes(page: Any, known: dict[int, set[str]]) -> set[str]:
    found: set[str] = set()
    for font in _fonts(_entry(page, "/Resources")):
        stream: Any = _entry(font, "/ToUnicode")
        if hasattr(stream, "get_data"):
            if id(stream) not in known:
                known[id(stream)] = font_shapes(stream.get_data())
            found |= known[id(stream)]
    return found


def _letters(text: str) -> Counter[str]:
    """Count letters. Some have several codes for one look, and fonts name any of them."""
    text = fold(unicodedata.normalize("NFKC", text)).translate(_SAME_LOOK)
    return Counter(
        str(unicodedata.digit(ch)) if ch.isdigit() else ch for ch in text if ch.isalnum()
    )


def _covered(pictures: list[Box], size: tuple[float, float]) -> float:
    """Estimate how much of the page is under a picture."""
    points = [
        (size[0] * (x + 0.5) / 20, size[1] * (y + 0.5) / 20) for x in range(20) for y in range(20)
    ]
    return sum(any(a <= x <= c and b <= y <= d for a, b, c, d in pictures) for x, y in points) / 400


def _mark_pictures(page: Page, rows: list[list[Line]]) -> None:
    """Say where a picture was left out, unless text is printed there."""
    lines = [line for row in rows for line in row]
    for left, top, right, bottom in page.pictures:
        if right - left < 30 or bottom - top < 20:
            continue  # an icon or a rule
        width, y = 85.0, max(top + 12, 30)
        x = min(max(left, 18), page.size[0] - width - 18)
        free = all(
            line.right < x or line.left > x + width or line.y < y - 12 or line.y - line.size > y + 6
            for line in lines
        )
        if free and 12 <= y < page.size[1] - 4:
            mark = Line(x, x + width, y, 8, [Span(_PICTURE, y, 8)])
            lines.append(mark)
            rows.append([mark])
    rows.sort(key=lambda row: row[0].y)


def _read(
    page: Any, rendered: Any, ocr: str, known: dict[int, set[str]]
) -> tuple[Page, list[list[Line]]]:
    with LOCK:
        size = rendered.get_size()
    if not (0 < size[0] <= _SIDE_LIMIT and 0 < size[1] <= _SIDE_LIMIT):
        raise DocumentError("page_limit", "A page is larger than A2 paper.")
    found = read_page(rendered, _shapes(page, known))
    # A scan can have a line of real text, such as the header of a fax.
    scan = len(found.glyphs) < 100 and _covered(found.pictures, size) >= 0.5
    if found.glyphs and not scan:
        try:
            # Require the second reader to find the same letters.
            if _letters(found.everything + found.doubled) != _letters(page.extract_text()):
                raise DocumentError("ambiguous_text")
            return found, build_rows(found)
        except DocumentError as error:
            if not ocr or str(error) == "document_limit":
                raise
    elif not found.glyphs and (found.blank or not (found.pictures or ocr)):
        if found.blank:
            return found, []
        raise DocumentError("unsupported_text")
    if not ocr:
        raise DocumentError("image_requires_ocr")
    found.pictures.clear()
    return found, _ocr(rendered, _language(ocr))


def _language(ocr: str) -> str:
    packs = installed_languages()
    if ocr not in packs:
        _tesseract()  # says so when Tesseract itself is missing
        raise DocumentError("ocr_pack_missing")
    # Latin email addresses and IDs are common even on non-Latin pages.
    return f"{ocr}+eng" if ocr != "eng" and "eng" in packs else ocr


def convert_pdf(data: bytes, run: Run, *, ocr: str) -> bytes:
    reader = PdfReader(BytesIO(data), strict=True)
    _refuse(reader, _inventory(reader))
    writer = PageWriter()
    budget = _CONTENT_LIMIT
    known: dict[int, set[str]] = {}
    expected = []
    with LOCK:
        original = pdfium.PdfDocument(data)
    try:
        if len(original) != len(reader.pages):
            raise DocumentError("ambiguous_text")
        for i, page in enumerate(reader.pages):
            run.check()
            used = _content_size(page)
            budget -= used
            if budget < 0 or used > _PAGE_LIMIT:
                raise DocumentError("document_limit")
            with LOCK:
                rendered = original[i]
            try:
                found, rows = _read(page, rendered, ocr, known)
            finally:
                with LOCK:
                    rendered.close()
            for row in rows:
                for line in row:
                    for span in line.spans:
                        span.text = writer.drawable(span.text)
            writer.fit(rows)
            before = page_text(rows)
            mask_rows(rows, run)
            if run.preview and before:
                run.preview(before, page_text(rows))
            run.result.records += 1
            run.result.scanned_fields += bool(before)
            _mark_pictures(found, rows)
            rows = [kept for row in rows if (kept := [line for line in row if line.text.strip()])]
            if run.preserve_formatting:
                pages = writer.add_page(found.size, rows)
            else:
                pages = writer.add_text(rows)
            expected.append((pages, _letters(page_text(rows))))
        if not any(letters for _, letters in expected):
            raise DocumentError("unsupported_text")
    finally:
        with LOCK:
            original.close()
    result = writer.finish()
    _verify(result, expected)
    return result


def _verify(result: bytes, expected: list[tuple[int, Counter[str]]]) -> None:
    """Read the copy again. It must show exactly the masked text."""
    with LOCK:
        check = pdfium.PdfDocument(result)
    try:
        n = 0
        for pages, letters in expected:
            shown: Counter[str] = Counter()
            for _ in range(pages):
                with LOCK:
                    page = check[n]
                n += 1
                try:
                    found = read_page(page)
                finally:
                    with LOCK:
                        page.close()
                visible = _letters("".join(g.text for g in found.glyphs))
                if visible != _letters(found.everything):
                    raise DocumentError("output_mismatch")
                shown += visible
            if shown != letters:
                raise DocumentError("output_mismatch")
    finally:
        with LOCK:
            check.close()
