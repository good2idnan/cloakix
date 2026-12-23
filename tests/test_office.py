"""Reopen generated documents and inspect every archive part, including metadata."""

from zipfile import ZipFile

import pytest

from cloakix.documents import DocumentError, mask_file

pytest.importorskip("defusedxml")
xl = pytest.importorskip("openpyxl")
word = pytest.importorskip("docx")

MARK = "sensitive@example.org"
HIDDEN = "[REDACTED]"


def assert_clean(path):
    with ZipFile(path) as file:
        for name in file.namelist():
            assert b"sensitive" not in file.read(name)
            assert "sensitive" not in name


def test_excel_values_hidden_sheets_comments_formula_cache_and_properties(tmp_path):
    from openpyxl.comments import Comment

    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    wb.properties.creator = MARK
    sheet = wb.active
    sheet.title = "sensitive"
    sheet.append(["hello " + MARK, 42, True, '="sensitive"', "=literal"])
    sheet["E1"].data_type = "s"
    sheet["A1"].comment = Comment(MARK, MARK)
    sheet.oddHeader.center.text = MARK
    sheet["B2"] = "safe"
    sheet["B2"].hyperlink = "mailto:" + MARK
    sheet.row_dimensions[2].hidden = True
    for state in ("hidden", "veryHidden"):
        hidden = wb.create_sheet()
        hidden.sheet_state = state
        hidden["A1"] = MARK
    wb.save(src)
    with ZipFile(src) as archive:
        raw = {n: archive.read(n) for n in archive.namelist()}
    key = "xl/worksheets/sheet1.xml"
    raw[key] = raw[key].replace(b"</f><v></v>", b"</f><v>789456123</v>")
    assert b"789456123" in raw[key]
    with ZipFile(src, "w") as archive:
        for name, content in raw.items():
            archive.writestr(name, content)

    mask_file(src, dst)
    assert_clean(dst)
    with ZipFile(dst) as archive:
        assert b"789456123" not in archive.read(key)
    for cached in [True, False]:
        result = xl.load_workbook(dst, data_only=cached)
        assert result.active.title == "Sheet1"
        assert [c.value for c in result.active[1]] == [
            "hello " + HIDDEN,
            42,
            True,
            HIDDEN,
            "=literal",
        ]
        assert result.active["E1"].data_type == "s"
        assert result.active["A1"].comment is None
        assert result.active["B2"].hyperlink is None
        assert [s.sheet_state for s in result] == ["visible", "hidden", "veryHidden"]
        assert all(s["A1"].value == HIDDEN for s in result.worksheets[1:])
        result.close()


def test_word_split_runs_changes_comments_headers_and_tables(tmp_path):
    from docx.oxml import OxmlElement

    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = word.Document()
    doc.core_properties.author = MARK
    doc.core_properties.title = MARK
    p = doc.add_paragraph()
    run = p.add_run("sensitive")
    doc.add_comment(run, text=MARK, author=MARK)
    p.add_run("@example.org").bold = True
    p.add_run("hidden sensitive").font.hidden = True
    doc.sections[0].header.paragraphs[0].text = MARK
    doc.sections[0].footer.paragraphs[0].text = MARK
    doc.add_table(1, 2).cell(0, 0).text = "بريد " + MARK
    revisions = doc.add_paragraph()
    for kind, value in [("del", "removed sensitive"), ("ins", "approved " + MARK)]:
        revision = OxmlElement("w:" + kind)
        revision.append(revisions.add_run(value)._r)
        revisions._p.append(revision)
    doc.save(src)
    mask_file(src, dst)
    assert_clean(dst)
    out = word.Document(dst)
    assert [p.text for p in out.paragraphs] == [HIDDEN, "approved " + HIDDEN]
    assert out.tables[0].cell(0, 0).text == "بريد " + HIDDEN
    assert out.sections[0].header.paragraphs[0].text == HIDDEN
    assert out.sections[0].footer.paragraphs[0].text == HIDDEN
    assert not out.comments


def test_word_hides_a_field_that_was_never_completed(tmp_path):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = word.Document()
    for kind in ("begin", "end"):
        field = OxmlElement("w:fldChar")
        field.set(qn("w:fldCharType"), kind)
        doc.add_paragraph().add_run()._r.append(field)
        if kind == "begin":
            doc.add_paragraph("private cached value")
    doc.add_paragraph("shown")
    doc.save(src)
    mask_file(src, dst)
    assert [p.text for p in word.Document(dst).paragraphs if p.text] == ["shown"]
    with ZipFile(dst) as archive:
        assert b"private cached value" not in archive.read("word/document.xml")


@pytest.mark.parametrize(
    "extension,part,reason,words",
    [
        ("xlsx", "xl/vbaProject.bin", "unsupported_object", "macros"),
        ("xlsx", "xl/charts/chart1.xml", "unsupported_object", "charts"),
        ("docx", "word/media/picture.png", "invalid_document", "damaged"),
    ],
)
def test_office_refuses_embedded_content(tmp_path, extension, part, reason, words):
    src, dst = tmp_path / ("in." + extension), tmp_path / ("out." + extension)
    with ZipFile(src, "w") as package:
        package.writestr(part, MARK)
    with pytest.raises(DocumentError, match=reason) as error:
        mask_file(src, dst)
    assert words in error.value.message
    assert not dst.exists() and not list(tmp_path.glob(".cloakix-*"))


def test_preserved_word_styles_across_masked_runs(tmp_path):
    src, dst = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = word.Document()
    doc.add_heading("Report", level=1)
    paragraph = doc.add_paragraph()
    paragraph.alignment = 1
    paragraph.add_run("Email ").italic = True
    paragraph.add_run("sensitive").bold = True
    paragraph.add_run("@example.org today").underline = True
    doc.save(src)
    mask_file(src, dst, preserve_formatting=True)
    assert_clean(dst)
    title, p = word.Document(dst).paragraphs
    assert title.style.name == "Heading 1" and p.alignment == 1
    assert p.text == "Email [REDACTED] today"
    assert p.runs[0].italic and p.runs[1].bold and p.runs[2].underline


def test_preserved_sheet_dimensions_without_custom_literals(tmp_path):
    from openpyxl.styles import Font, PatternFill

    src, dst = tmp_path / "input.xlsx", tmp_path / "output.xlsx"
    wb = xl.Workbook()
    sheet = wb.active
    sheet.column_dimensions["A"].width = 32
    sheet.row_dimensions[1].height = 26
    sheet["A1"] = MARK
    sheet["A1"].font = Font(bold=True, color="FF552299")
    sheet["A1"].fill = PatternFill("solid", fgColor="FFDDEEAA")
    sheet["B1"] = 123
    sheet["B1"].number_format = '0 "sensitive"'
    sheet["C1"] = '="sensitive"'
    wb.save(src)
    mask_file(src, dst, preserve_formatting=True)
    assert_clean(dst)
    out = xl.load_workbook(dst)
    assert out.active["A1"].value == out.active["C1"].value == HIDDEN
    assert out.active["A1"].font.bold and out.active["A1"].fill.fgColor.rgb == "FFDDEEAA"
    assert out.active.column_dimensions["A"].width == 32
    assert out.active.row_dimensions[1].height == 26
    out.close()


def _rewrite(path, part, old, new):
    """Replace bytes in one package part. Fails if the pattern is missing."""
    import re
    from zipfile import ZIP_DEFLATED

    with ZipFile(path) as archive:
        parts = {n: archive.read(n) for n in archive.namelist()}
    parts[part], count = re.subn(old, new, parts[part], count=1)
    assert count == 1
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)


@pytest.mark.parametrize("method", ["bzip2", "lzma"])
def test_office_refuses_compression_without_output_limits(tmp_path, method):
    import zipfile

    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    wb.active["A1"] = "hello"
    wb.save(src)
    with ZipFile(src) as archive:
        parts = {n: archive.read(n) for n in archive.namelist()}
    compression = zipfile.ZIP_BZIP2 if method == "bzip2" else zipfile.ZIP_LZMA
    with ZipFile(src, "w", compression) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    with pytest.raises(DocumentError, match="invalid_archive"):
        mask_file(src, dst)
    assert not dst.exists()


def test_office_reads_no_more_than_the_declared_part_size():
    import struct
    import tracemalloc
    import zlib
    from io import BytesIO

    from cloakix import Masker
    from cloakix.documents._core import FilePolicy, Run
    from cloakix.documents.office import _unpack
    from cloakix.gateway import Policy

    # One deflated part declares 4 bytes but really expands to 32 MiB.
    head, name = b"<a/>", b"extra.xml"
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    stream = packer.compress(head + b" " * (32 * 1024 * 1024)) + packer.flush()
    crc = zlib.crc32(head)
    local = struct.pack(
        "<IHHHHHIIIHH", 0x04034B50, 20, 0, 8, 0, 0x21, crc, len(stream), len(head), len(name), 0
    )
    central = struct.pack(
        "<IHHHHHHIIIHHHHHII",
        *(0x02014B50, 20, 20, 0, 8, 0, 0x21, crc, len(stream), len(head), len(name)),
        *(0, 0, 0, 0, 0, 0),
    )
    body = local + name + stream
    end = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1, len(central) + len(name), len(body), 0)
    run = Run(FilePolicy(), Policy(Masker(ner=False)), None)
    tracemalloc.start()
    try:
        clean = _unpack(body + central + name + end, run)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    with ZipFile(BytesIO(clean)) as archive:
        assert archive.read("extra.xml") == head
    assert peak < 8 * 1024 * 1024


def test_excel_reads_rows_beyond_a_wrong_dimension(tmp_path):
    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    for row in (["Note", "first"], ["Contact", MARK], ["Note", "last"]):
        wb.active.append(row)
    wb.save(src)
    _rewrite(src, "xl/worksheets/sheet1.xml", rb'<dimension ref="[^"]+"', b'<dimension ref="A1"')
    mask_file(src, dst)
    rows = [[c.value for c in row] for row in xl.load_workbook(dst).active.iter_rows()]
    assert rows == [["Note", "first"], ["Contact", HIDDEN], ["Note", "last"]]


def test_excel_refuses_rows_out_of_order(tmp_path):
    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    wb.active.append(["first"])
    wb.active.append(["second"])
    wb.save(src)
    _rewrite(src, "xl/worksheets/sheet1.xml", rb'<row r="1"', b'<row r="5"')
    with pytest.raises(DocumentError, match="unsupported_layout"):
        mask_file(src, dst)


def test_repeated_excel_strings_are_scanned_once(tmp_path, monkeypatch):
    from cloakix.documents._core import Run

    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    for i in range(1, 51):
        wb.active.cell(i, 1, "Call " + MARK + " today. " * 40)
    wb.save(src)
    calls = []
    scan = Run._replace

    def counting(self, text, *args):
        calls.append(text)
        return scan(self, text, *args)

    monkeypatch.setattr(Run, "_replace", counting)
    result = mask_file(src, dst)
    assert len(calls) == 1
    assert result.scanned_fields == result.replacements == 50
    assert {c.value for c in xl.load_workbook(dst).active["A"]} == {
        "Call " + HIDDEN + " today. " * 40
    }


def test_word_keeps_runs_marked_visible(tmp_path):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = word.Document()
    p = doc.add_paragraph()
    p.add_run("shown ")
    visible = OxmlElement("w:vanish")
    visible.set(qn("w:val"), "0")
    p.add_run("also shown")._r.get_or_add_rPr().append(visible)
    p.add_run(" secret").font.hidden = True
    doc.save(src)
    mask_file(src, dst)
    assert [p.text for p in word.Document(dst).paragraphs] == ["shown also shown"]


def test_word_skips_table_rows_deleted_with_tracked_changes(tmp_path):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = word.Document()
    table = doc.add_table(2, 1)
    table.cell(0, 0).text = "kept"
    table.cell(1, 0).text = "removed row"
    deleted = OxmlElement("w:del")
    deleted.set(qn("w:id"), "1")
    deleted.set(qn("w:author"), "Reviewer")
    table.rows[1]._tr.get_or_add_trPr().append(deleted)
    doc.save(src)
    mask_file(src, dst)
    out = word.Document(dst)
    assert [c.text for row in out.tables[0].rows for c in row.cells] == ["kept"]


def test_word_reads_nested_header_paragraphs_once(tmp_path):
    src, dst = tmp_path / "in.docx", tmp_path / "out.docx"
    doc = word.Document()
    doc.sections[0].header.paragraphs[0].text = "outer"
    doc.save(src)
    nested = b"<w:t>outer</w:t></w:r><w:p><w:r><w:t> inner</w:t></w:r></w:p></w:p>"
    _rewrite(src, "word/header1.xml", rb"<w:t>outer</w:t></w:r></w:p>", nested)
    mask_file(src, dst)
    out = word.Document(dst)
    assert [p.text for p in out.sections[0].header.paragraphs] == ["outer inner"]


def test_office_warnings_do_not_print_cell_values(tmp_path):
    import os
    import subprocess
    import sys

    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    # A phone number in a date-formatted cell makes openpyxl warn with the raw value.
    wb.active["A1"] = 966551234567
    wb.active["A1"].number_format = "yyyy-mm-dd"
    wb.save(src)
    done = subprocess.run(
        [sys.executable, "-m", "cloakix", "file", str(src), str(dst)],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "966551234567" not in done.stderr


def test_excel_limits_text_repeated_through_shared_strings(tmp_path, monkeypatch):
    from cloakix.documents import office

    monkeypatch.setattr(office, "_TEXT_LIMIT", 1000)
    src, dst = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    wb = xl.Workbook()
    for i in range(1, 31):
        wb.active.cell(i, 1, "x" * 50)
    wb.save(src)
    with pytest.raises(DocumentError, match="document_limit"):
        mask_file(src, dst)
    assert not dst.exists()
