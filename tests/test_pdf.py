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


def test_pdf_allows_shapes_but_not_attachments(tmp_path):
    from cloakix.documents.pdf import inspect_pdf

    src, dst = sample(tmp_path, layout=True)
    mask_file(src, dst)
    assert pdf.PdfReader(dst).pages[0].extract_text().strip() == "Email [REDACTED]"
    dst.unlink()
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


def test_pdf_masks_every_column(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    src, dst = tmp_path / "columns.pdf", tmp_path / "output.pdf"
    canvas = Canvas(str(src))
    canvas.drawString(42, 746, "Left column")
    canvas.drawString(260, 746, MARK)
    canvas.save()
    mask_file(src, dst)
    text = pdf.PdfReader(dst).pages[0].extract_text()
    assert "Left column" in text and "[REDACTED]" in text and "nora" not in text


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


def test_keep_pdf_position_and_type(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    canvas = Canvas(str(src), pagesize=(420, 600))
    canvas.setFont("Helvetica-Bold", 17)
    canvas.drawString(55, 500, "Contact " + MARK)
    canvas.save()
    mask_file(src, dst, preserve_formatting=True)
    page = pdf.PdfReader(dst).pages[0]
    assert tuple(page.mediabox)[2:] == (420, 600)
    assert page.extract_text().strip() == "Contact [REDACTED]"
    assert b"55.00 500.00" in page.get_contents().get_data()
    assert any("Bold" in f.get_object()["/BaseFont"] for f in page["/Resources"]["/Font"].values())


@pytest.mark.parametrize(
    "lang,word",
    [
        ("eng", "Contact"),
        ("fra", "Courrier"),
        ("deu", "Kontakt"),
        ("spa", "Correo"),
        ("ara", "مرحبا بالعالم"),
        ("hin", "नमस्ते दुनिया"),
        ("urd", "خوش آمدید"),
    ],
)
def test_language_scan_with_latin_email(tmp_path, lang, word):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from cloakix.documents.pdf import installed_languages
    from cloakix.documents.pdf_layout import PageWriter
    from cloakix.documents.pdf_text import Line, Span

    if not {lang, "eng"}.issubset(installed_languages()):
        pytest.skip("language packs not installed")
    page = PageWriter()
    title = Line(40, 400, 70, 28, [Span(word, 70, 28)], rtl=lang in ("ara", "urd"))
    try:
        page.add_page((540, 200), [[title], [Line(40, 400, 135, 24, [Span(MARK, 135, 24)])]])
    except DocumentError as error:
        if str(error) == "font_required":
            pytest.skip("script font missing")
        raise
    src, dst = tmp_path / "scan.pdf", tmp_path / "out.pdf"
    doc = pdfium.PdfDocument(page.finish())
    try:
        image = doc[0].render(scale=3).to_pil()
        canvas = Canvas(str(src), pagesize=(540, 200))
        canvas.drawImage(ImageReader(image), 0, 0, width=540, height=200)
        canvas.save()
    finally:
        doc.close()
    result = mask_file(src, dst, ocr=lang, preserve_formatting=True)
    assert result.replacements >= 1
    masked = pdf.PdfReader(dst).pages[0]
    assert not masked.images
    assert "nora" not in masked.extract_text()
    assert "REDACTED" in masked.extract_text()


def test_tesseract_is_never_run_from_the_current_folder(tmp_path, monkeypatch):
    import os
    import sys

    from cloakix.documents import pdf as reader

    planted = tmp_path / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
    planted.write_bytes(b"")
    planted.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CLOAKIX_TESSERACT", raising=False)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", "relative"]))
    try:
        command = reader._tesseract()
    except DocumentError as exc:
        assert str(exc) == "tesseract_required"
    else:
        assert Path(command[0]).is_absolute()
        assert Path(command[0]).resolve() != planted.resolve()


def test_tesseract_path_setting_must_be_absolute(tmp_path, monkeypatch):
    import sys

    from cloakix.documents import pdf as reader

    exe = tmp_path / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
    exe.write_bytes(b"")
    exe.chmod(0o755)
    monkeypatch.setenv("CLOAKIX_TESSERACT", str(exe))
    assert reader._tesseract()[0] == str(exe)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CLOAKIX_TESSERACT", exe.name)
    with pytest.raises(DocumentError, match="tesseract_required"):
        reader._tesseract()


def test_pdf_parser_messages_stay_out_of_logs():
    import logging

    import cloakix.documents.pdf  # noqa: F401

    assert logging.getLogger("pypdf.generic").getEffectiveLevel() == logging.CRITICAL


def test_pdf_limits_total_page_content(tmp_path, monkeypatch):
    from cloakix.documents import pdf as reader

    src, dst = sample(tmp_path)
    monkeypatch.setattr(reader, "_CONTENT_LIMIT", 64)
    with pytest.raises(DocumentError, match="document_limit"):
        mask_file(src, dst)
    assert not dst.exists()
