"""Strict, text-only PDF reconstruction. No source objects are copied."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import Any

import pypdfium2 as pdfium
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from ._core import DocumentError, Run
from .pdf_layout import Line, PageWriter

# pypdf and fpdf2 messages can quote raw document bytes, such as a malformed font map.
# Keep them out of logs unless the application configured these loggers itself.
for _name in ("pypdf", "fpdf"):
    if logging.getLogger(_name).level == logging.NOTSET:
        logging.getLogger(_name).setLevel(logging.CRITICAL)

# Decompressed page drawing commands per document. Simple text pages use a few KB each.
_CONTENT_LIMIT = 4 * 1024 * 1024

# PDFium's native API must not be called concurrently from multiple threads.
_LOCK = Lock()
_TEXT_OPS = frozenset(b"q Q cm BT ET Tf TL Tm Td TD T* Tj TJ Tc Tw Tz Ts Tr rg RG g G k K".split())


@dataclass(frozen=True)
class PDFInventory:
    pages: int
    metadata_fields: int
    attachments: bool
    annotations: int
    images: int
    interactive: bool


def _inventory(reader: PdfReader) -> PDFInventory:
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 50:
        raise DocumentError("unsupported_pdf")
    root = reader.root_object
    names = root.get("/Names", {})
    names = names.get_object() if hasattr(names, "get_object") else names
    images = annotations = 0
    page: Any
    for page in reader.pages:
        annotations += len(page["/Annots"]) if "/Annots" in page else 0
        resources = _dictionary(page, "/Resources")
        if "/XObject" in resources:
            images += sum(
                obj.get_object().get("/Subtype") == "/Image"
                for obj in resources["/XObject"].values()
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


def _dictionary(source: Any, name: str) -> Any:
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


def _ocr(page: Any, language: str, layout: list[Line]) -> str:
    command = _tesseract()
    with _LOCK:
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
    lines: dict[tuple[str, ...], list[str]] = {}
    for row in response.stdout.decode("utf-8").splitlines()[1:]:
        cols = row.split("\t", 11)
        if len(cols) != 12:
            raise DocumentError("ocr_failed")
        key = tuple(cols[1:5])
        if cols[0] == "4":
            x, y, width, height = (int(n) / 3 for n in cols[6:10])
            layout.append(Line(x, y + height, height, width=width))
            lines[key] = []
        if cols[0] == "5":
            word = cols[-1].replace("\u200f", "").replace("\u200e", "").strip()
            if word:
                lines[key].append(word)
    if not lines or any(not words for words in lines.values()):
        raise DocumentError("ocr_failed")
    return "\n".join(" ".join(words) for words in lines.values())


def _plain(page: Any, rendered: Any, ocr: str, layout: list[Line]) -> str:
    if page.rotation or "/AA" in page or "/AF" in page:
        raise DocumentError("unsupported_layout")
    content = page.get_contents()
    if content is None:
        raise DocumentError("unsupported_layout")
    ops = content.operations
    resources = _dictionary(page, "/Resources")
    objects = _dictionary(resources, "/XObject")
    with _LOCK:
        width, height = rendered.get_size()
        if not (0 < width <= 1200 and 0 < height <= 1200):
            raise DocumentError("page_limit")
    if objects:
        if not ocr:
            raise DocumentError("image_requires_ocr")
        if (
            len(objects) != 1
            or next(iter(objects.values())).get_object().get("/Subtype") != "/Image"
            or sum(op == b"Do" for _, op in ops) != 1
            or any(
                op not in {b"cm", b"q", b"Q", b"Do", b"BT", b"ET", b"Tf", b"TL"} for _, op in ops
            )
        ):
            raise DocumentError("unsupported_layout")
        return _ocr(rendered, ocr, layout)
    origin = previous = None
    for operands, op in ops:
        if op not in _TEXT_OPS or (op == b"Tr" and operands[0] != 0):
            raise DocumentError("unsupported_layout")
        if op in (b"Tm", b"cm") and operands[:4] != [1, 0, 0, 1]:
            raise DocumentError("unsupported_layout")
        if op == b"cm" and operands[4:] != [0, 0]:
            raise DocumentError("unsupported_layout")
        if op == b"Tm":
            x, y = operands[4:]
            if origin is not None and (x != origin or y >= previous):
                raise DocumentError("unsupported_layout")
            origin, previous = x, y
        if op in (b"Td", b"TD") and (operands[0] != 0 or operands[1] >= 0):
            raise DocumentError("unsupported_layout")

    def capture(value: str, cm: Any, tm: Any, font: Any, size: float) -> None:
        if value.strip():
            base = str((font or {}).get("/BaseFont", "")).lower()
            style = ("B" if "bold" in base else "") + (
                "I" if "italic" in base or "oblique" in base else ""
            )
            layout.append(Line(float(tm[4]), height - float(tm[5]), float(size), style))

    text = page.extract_text(visitor_text=capture).strip()
    # Require the second parser to agree on the extracted sequence.
    if _read_page(rendered) != text.replace("\r\n", "\n"):
        raise DocumentError("ambiguous_text")
    return text


def _read_page(page: Any) -> str:
    with _LOCK:
        layer = page.get_textpage()
        try:
            return str(layer.get_text_bounded()).replace("\r\n", "\n").strip()
        finally:
            layer.close()


def _write(canvas: Canvas, text: str) -> None:
    # Reflow on a fresh page. Refuse glyph substitution, clipping and overflow.
    if not text.strip() or any(
        c != "\n" and not (32 <= ord(c) <= 126 or 161 <= ord(c) <= 255) for c in text
    ):
        raise DocumentError("unsupported_text")
    lines = text.splitlines()
    if len(lines) > 50 or any(canvas.stringWidth(s, "Helvetica", 11) > 528 for s in lines):
        raise DocumentError("unsupported_layout")
    canvas.setFont("Helvetica", 11)
    for i, line in enumerate(lines):
        canvas.drawString(42, 746 - i * 14, line)
    canvas.showPage()


def convert_pdf(data: bytes, run: Run, *, ocr: str) -> bytes:
    reader = PdfReader(BytesIO(data), strict=True)
    info = _inventory(reader)
    if info.attachments or info.interactive or info.annotations:
        raise DocumentError("unsupported_object")
    if ocr and info.images:
        packs = installed_languages()
        if ocr not in packs:
            raise DocumentError("ocr_pack_missing")
        # Latin email addresses and IDs are common even on non-Latin pages.
        if ocr != "eng" and "eng" in packs:
            ocr += "+eng"
    output = BytesIO()
    canvas = Canvas(output, pagesize=(612, 792), invariant=1)
    canvas.setAuthor("Cloakix")
    expected = []
    writer = (
        PageWriter()
        if run.preserve_formatting or ocr.split("+")[0] in ("ara", "urd", "hin")
        else None
    )
    with _LOCK:
        original = pdfium.PdfDocument(data)
    budget = _CONTENT_LIMIT
    try:
        for i, page in enumerate(reader.pages):
            run.check()
            # Measure the drawing commands with pypdf's bounded decoder before PDFium loads
            # the page. A few KB can expand to gigabytes, and pages can share one stream.
            content = page.get_contents()
            budget -= len(content.get_data()) if content is not None else 0
            if budget < 0:
                raise DocumentError("document_limit")
            with _LOCK:
                rendered = original[i]
            try:
                layout: list[Line] = []
                text = _plain(page, rendered, ocr, layout)
                with _LOCK:
                    size = rendered.get_size()
            finally:
                with _LOCK:
                    rendered.close()
            safe = run.apply(text)
            if writer:
                writer.add(safe, size, layout, run.preserve_formatting)
            else:
                _write(canvas, safe)
            expected.append(safe)
            run.result.records += 1
    finally:
        with _LOCK:
            original.close()
    if writer:
        result = writer.finish()
    else:
        canvas.save()
        result = output.getvalue()
    with _LOCK:
        check = pdfium.PdfDocument(result)
    try:
        for i, value in enumerate(expected):
            with _LOCK:
                rendered = check[i]
            try:
                extracted = _read_page(rendered)
                if not extracted or (not writer and extracted != value):
                    raise DocumentError("output_mismatch")
                if writer:
                    writer.verify(value, extracted)
            finally:
                with _LOCK:
                    rendered.close()
    finally:
        with _LOCK:
            check.close()
    return result
