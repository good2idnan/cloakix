"""Strict, text-only PDF reconstruction. No source objects are copied."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import Any

import pypdfium2 as pdfium
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from ._core import DocumentError, Run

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


def _ocr(page: Any) -> str:
    exe = shutil.which("tesseract")
    if not exe:
        default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        if not default.is_file():
            raise DocumentError("tesseract_required")
        exe = str(default)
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
            [exe, "stdin", "stdout", "-l", "eng", "--psm", "6"],
            input=raw.getvalue(),
            capture_output=True,
            timeout=45,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise DocumentError("ocr_failed") from None
    return response.stdout.decode("utf-8").strip()


def _plain(page: Any, rendered: Any, ocr: bool) -> str:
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
        return _ocr(rendered)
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
    text = page.extract_text().strip()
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


def convert_pdf(data: bytes, run: Run, *, ocr: bool) -> bytes:
    reader = PdfReader(BytesIO(data), strict=True)
    info = _inventory(reader)
    if info.attachments or info.interactive or info.annotations:
        raise DocumentError("unsupported_object")
    output = BytesIO()
    canvas = Canvas(output, pagesize=(612, 792), invariant=1)
    canvas.setAuthor("Cloakix")
    expected = []
    with _LOCK:
        original = pdfium.PdfDocument(data)
    try:
        for i, page in enumerate(reader.pages):
            run.check()
            with _LOCK:
                rendered = original[i]
            try:
                text = _plain(page, rendered, ocr)
            finally:
                with _LOCK:
                    rendered.close()
            safe = run.apply(text)
            _write(canvas, safe)
            expected.append(safe)
            run.result.records += 1
    finally:
        with _LOCK:
            original.close()
    canvas.save()
    result = output.getvalue()
    with _LOCK:
        check = pdfium.PdfDocument(result)
    try:
        for i, value in enumerate(expected):
            with _LOCK:
                rendered = check[i]
            try:
                if _read_page(rendered) != value:
                    raise DocumentError("output_mismatch")
            finally:
                with _LOCK:
                    rendered.close()
    finally:
        with _LOCK:
            check.close()
    return result
