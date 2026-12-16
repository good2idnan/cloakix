"""Check both extracted content and actual rendered PDF pixels."""

import shutil
from io import BytesIO
from pathlib import Path

import pytest

from cloakix.documents import DocumentError, mask_file

pytest.importorskip("reportlab")
pytest.importorskip("PIL")
pdfium = pytest.importorskip("pypdfium2")
pdf = pytest.importorskip("pypdf")

MARK = "nora@example.org"


def sample(folder, image=False, layout=False):
    from reportlab.pdfgen.canvas import Canvas

    src = folder / "input.pdf"
    c = Canvas(str(src), pagesize=(612, 792))
    c.setAuthor("private-marker")
    if image:
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.lib.utils import ImageReader

        im = Image.new("RGB", (1200, 400), "white")
        ImageDraw.Draw(im).text(
            (50, 80), "Email " + MARK, font=ImageFont.load_default(size=54), fill="black"
        )
        c.drawImage(ImageReader(im), 0, 500, width=600, height=200)
    else:
        c.drawString(42, 746, "Email " + MARK)
        if layout:
            c.rect(0, 0, 100, 100)
        c.showPage()
        c.drawString(42, 746, "Reference copy")
    c.save()
    return src, folder / "masked.pdf"


def test_two_page_rebuilt_and_rendered(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    from cloakix.documents.pdf import inspect_pdf

    src, dst = sample(tmp_path)
    assert inspect_pdf(src).pages == 2 and inspect_pdf(src).metadata_fields
    assert mask_file(src, dst).records == 2
    result = pdf.PdfReader(dst)
    assert "private-marker" not in str(result.metadata)
    assert result.pages[0].extract_text().strip() == "Email [REDACTED]"
    assert result.pages[1].extract_text().strip() == "Reference copy"
    assert all(b"nora" not in p.get_contents().get_data() for p in result.pages)
    expected = BytesIO()
    c = Canvas(expected, pagesize=(612, 792))
    c.setFont("Helvetica", 11)
    c.drawString(42, 746, "Email [REDACTED]")
    c.save()

    def pixels(data):
        doc = pdfium.PdfDocument(data)
        try:
            return doc[0].render(scale=1).to_pil().tobytes()
        finally:
            doc.close()

    assert pixels(dst.read_bytes()) == pixels(expected.getvalue())


def test_pdf_rejects_attachments_and_complex_layouts(tmp_path):
    from cloakix.documents.pdf import inspect_pdf

    src, dst = sample(tmp_path, layout=True)
    with pytest.raises(DocumentError, match="unsupported_layout"):
        mask_file(src, dst)
    writer = pdf.PdfWriter(clone_from=src)
    writer.add_attachment("attachment", MARK.encode())
    second = tmp_path / "attached.pdf"
    writer.write(second)
    assert inspect_pdf(second).attachments
    with pytest.raises(DocumentError, match="unsupported_object"):
        mask_file(second, dst)
    assert not dst.exists()


def test_scan_requires_opt_in(tmp_path):
    from cloakix.documents.pdf import inspect_pdf

    src, dst = sample(tmp_path, image=True)
    assert inspect_pdf(src).images == 1
    with pytest.raises(DocumentError, match="image_requires_ocr"):
        mask_file(src, dst)
    assert not dst.exists()


def test_pdf_refuses_multiple_columns(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    src, dst = tmp_path / "columns.pdf", tmp_path / "output.pdf"
    canvas = Canvas(str(src))
    canvas.drawString(42, 746, "Left column")
    canvas.drawString(260, 746, MARK)
    canvas.save()
    with pytest.raises(DocumentError, match="unsupported_layout"):
        mask_file(src, dst)
    assert not dst.exists()


@pytest.mark.skipif(
    not (
        shutil.which("tesseract") or Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists()
    ),
    reason="requires local Tesseract",
)
def test_ocr_returns_fresh_text_only(tmp_path):
    from cloakix.documents.pdf import inspect_pdf

    src, dst = sample(tmp_path, image=True)
    mask_file(src, dst, ocr=True)
    assert inspect_pdf(dst).images == 0
    text = pdf.PdfReader(dst).pages[0].extract_text()
    assert "nora" not in text and "[REDACTED]" in text
