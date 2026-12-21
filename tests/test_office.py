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


def test_word_does_not_expose_a_multi_paragraph_field(tmp_path):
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
    doc.save(src)
    with pytest.raises(DocumentError, match="unsupported_layout"):
        mask_file(src, dst)
    assert not dst.exists()


@pytest.mark.parametrize(
    "extension,part", [("xlsx", "xl/vbaProject.bin"), ("docx", "word/media/picture.png")]
)
def test_office_refuses_embedded_content(tmp_path, extension, part):
    src, dst = tmp_path / ("in." + extension), tmp_path / ("out." + extension)
    with ZipFile(src, "w") as package:
        package.writestr(part, MARK)
    with pytest.raises(DocumentError, match="unsupported_object"):
        mask_file(src, dst)
    assert not dst.exists() and not list(tmp_path.glob(".cloakix-*"))
