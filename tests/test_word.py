"""Word files as people write them: headers, page numbers, tables, notes, boxes and fields."""

import re
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from cloakix.documents import DocumentError, mask_file

pytest.importorskip("defusedxml")
word = pytest.importorskip("docx")

HIDDEN = "[REDACTED]"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006"
SPACES = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    f' xmlns:r="{OFFICE}/relationships" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
)
ROOTS = {"header": "hdr", "footer": "ftr"}


def package(folder, body, **parts):
    """Write a small Word file by hand. Parts are header1="…", footnotes="…" and so on."""
    kinds = {name: name.rstrip("0123456789") for name in parts}
    types = "".join(
        f'<Override PartName="/word/{name}.xml" ContentType="application/vnd.openxmlformats'
        f'-officedocument.wordprocessingml.{kind}+xml"/>'
        for name, kind in {"document": "document.main", **kinds}.items()
    )
    links = "".join(
        f'<Relationship Id="{name}" Type="{OFFICE}/relationships/{kind}" Target="{name}.xml"/>'
        for name, kind in kinds.items()
    )
    package_of = "http://schemas.openxmlformats.org/package/2006"
    related = f'<Relationships xmlns="{package_of}/relationships">'
    files = {
        "[Content_Types].xml": f'<Types xmlns="{package_of}/content-types"><Default'
        ' Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f"{types}</Types>",
        "_rels/.rels": f'{related}<Relationship Id="r1" Target="word/document.xml"'
        f' Type="{OFFICE}/relationships/officeDocument"/></Relationships>',
        "word/_rels/document.xml.rels": f"{related}{links}</Relationships>",
        "word/document.xml": f"<w:document {SPACES}><w:body>{body}</w:body></w:document>",
    }
    for name, content in parts.items():
        root = ROOTS.get(kinds[name], kinds[name])
        files[f"word/{name}.xml"] = f"<w:{root} {SPACES}>{content}</w:{root}>"
    path = folder / "in.docx"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def p(*content, style=""):
    inner = "".join(c if c.startswith("<") else f"<w:r><w:t>{c}</w:t></w:r>" for c in content)
    return f"<w:p><w:pPr>{style}</w:pPr>{inner}</w:p>"


def field(code, shown):
    marks = [
        f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "separate", "end")
    ]
    return (
        f"{marks[0]}<w:r><w:instrText>{code}</w:instrText></w:r>{marks[1]}"
        f"<w:r><w:t>{shown}</w:t></w:r>{marks[2]}"
    )


def table(*rows, before=""):
    cells = [
        "".join(c if c.startswith("<w:tc>") else f"<w:tc>{p(c)}</w:tc>" for c in row)
        for row in rows
    ]
    return (
        f"<w:tbl><w:tblPr>{before}</w:tblPr>"
        + "".join(f"<w:tr>{c}</w:tr>" for c in cells)
        + "</w:tbl>"
    )


def mask(source, **options):
    options.setdefault("preserve_formatting", True)
    target = source.with_name("out.docx")
    target.unlink(missing_ok=True)
    result = mask_file(source, target, **options)
    with ZipFile(target) as archive:
        everything = " ".join(archive.read(n).decode("utf8", "ignore") for n in archive.namelist())
    assert "private" not in everything and "0551234567" not in everything
    return result, word.Document(target), everything


def texts(place):
    return [paragraph.text for paragraph in place.paragraphs]


def test_headers_and_footers_of_every_kind(tmp_path):
    def area(kind, name, use):
        return f'<w:{kind}Reference w:type="{use}" r:id="{name}"/>'

    kinds = ("header", "footer")
    uses = {1: "default", 2: "first", 3: "even"}
    first = "".join(area(kind, f"{kind}{n}", use) for kind in kinds for n, use in uses.items())
    body = p("One", style=f"<w:sectPr>{first}<w:titlePg/></w:sectPr>")
    body += p("Two", style="<w:sectPr/>") + p("Three")
    body += f"<w:sectPr>{area('header', 'header4', 'default')}</w:sectPr>"
    parts = {
        f"{kind}{n}": p(f"{kind} {use} 0551234567") for kind in kinds for n, use in uses.items()
    }
    parts["header4"] = p("header last 0551234567")
    source = package(tmp_path, body, **parts, settings="<w:evenAndOddHeaders/>")
    for keep in (True, False):
        _, out, _ = mask(source, preserve_formatting=keep)
        assert texts(out) == ["One", "Two", "Three"] and len(out.sections) == 3
        one, two, three = out.sections
        shown = [
            (one.header, "header default"),
            (one.first_page_header, "header first"),
            (one.even_page_header, "header even"),
            (one.footer, "footer default"),
            (one.first_page_footer, "footer first"),
            (one.even_page_footer, "footer even"),
            (two.header, "header default"),
            (three.header, "header last"),
            (three.footer, "footer default"),
        ]
        assert [texts(area) for area, _ in shown] == [[f"{text} {HIDDEN}"] for _, text in shown]
        assert two.header.is_linked_to_previous and three.footer.is_linked_to_previous
        assert one.different_first_page_header_footer
        assert not two.different_first_page_header_footer
        assert out.settings.odd_and_even_pages_header_footer


def test_page_numbers_stay_live(tmp_path):
    footer = p(
        "Page ",
        field(" PAGE ", "7"),
        " of ",
        '<w:fldSimple w:instr="NUMPAGES"><w:r><w:t>9</w:t></w:r></w:fldSimple>',
    )
    body = p("Text") + '<w:sectPr><w:footerReference w:type="default" r:id="footer1"/></w:sectPr>'
    _, out, _ = mask(package(tmp_path, body, footer1=footer))
    xml = out.sections[0].footer.paragraphs[0]._p.xml
    assert re.findall(r'w:instr="(\w+)"', xml) == ["PAGE", "NUMPAGES"]
    assert re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml) == ["Page ", "7", " of ", "9"]


def test_only_the_shown_text_of_a_field_is_read(tmp_path):
    link = field(' HYPERLINK "mailto:private@example.org" ', "Call 0551234567")
    lines = [
        p("Contact: ", link),
        p("Dear ", field(" MERGEFIELD private_name ", "private value"), ", welcome"),
        p(field(" FORMTEXT ", "private entry")),
        p("See page ", field(" PAGEREF _Ref1 ", "4")),
        p("Before ", field(' IF 1 = 1 "private" "private" ', "private result"), " after"),
    ]
    _, out, everything = mask(package(tmp_path, "".join(lines)))
    assert texts(out) == [
        f"Contact: Call {HIDDEN}",
        f"Dear {HIDDEN}, welcome",
        HIDDEN,
        "See page 4",
        f"Before {HIDDEN} after",
    ]
    assert "mailto" not in everything and "MERGEFIELD" not in everything


def test_a_field_over_several_paragraphs(tmp_path):
    begin, separate, end = (
        f'<w:r><w:fldChar w:fldCharType="{k}"/></w:r>' for k in ("begin", "separate", "end")
    )
    code = "<w:r><w:instrText>TOC \\o private</w:instrText></w:r>"
    body = p(begin, code, separate, "Visit 1") + p("Call 0551234567 now") + p(end) + p("After")
    assert texts(mask(package(tmp_path, body))[1]) == ["Visit 1", f"Call {HIDDEN} now", "", "After"]
    # The value of a form field is replaced in each of its paragraphs and cells.
    code = "<w:r><w:instrText>FORMTEXT</w:instrText></w:r>"
    body = p("Entry: ", begin, code, separate, "private one") + p("private two") + p()
    body += table(["private three"]) + p("private four", end, " thanks") + p("After")
    _, out, _ = mask(package(tmp_path, body))
    assert texts(out) == [f"Entry: {HIDDEN}", HIDDEN, "", f"{HIDDEN} thanks", "After"]
    assert out.tables[0].cell(0, 0).text == HIDDEN


def test_text_boxes_are_read_once_and_pictures_leave_a_mark(tmp_path):
    box = f"<w:txbxContent>{p('Box 0551234567')}</w:txbxContent>"
    drawing = (
        "<w:r><mc:AlternateContent>"
        f"<mc:Choice Requires='wps'><w:drawing>{box}</w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict>{box}</w:pict></mc:Fallback></mc:AlternateContent></w:r>"
    )
    picture = '<w:r><w:drawing><a:blip r:embed="private"/></w:drawing></w:r>'
    line = "<w:r><w:drawing><a:ln/></w:drawing></w:r>"
    _, out, _ = mask(package(tmp_path, p("Before", drawing) + p(picture, "Logo") + p(line, "Line")))
    assert texts(out) == ["Before", f"Box {HIDDEN}", "[PICTURE REMOVED] Logo", "Line"]


def test_notes_follow_the_text(tmp_path):
    def note(kind, number, text):
        return f'<w:{kind} w:id="{number}">{p(text)}</w:{kind}>'

    body = p(
        "First",
        '<w:r><w:footnoteReference w:id="2"/></w:r>',
        " and second",
        '<w:r><w:endnoteReference w:id="2"/></w:r>',
    )
    source = package(
        tmp_path,
        body,
        footnotes=note("footnote", 0, "private separator") + note("footnote", 2, "Call 0551234567"),
        endnotes=note("endnote", 2, "Source: report"),
    )
    assert texts(mask(source)[1]) == [
        "First[1] and second[2]",
        f"[1] Call {HIDDEN}",
        "[2] Source: report",
    ]


def test_merged_and_nested_tables(tmp_path):
    wide = f'<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>{p("Wide")}</w:tc>'
    down = f'<w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr>{p("Down")}</w:tc>'
    more = f"<w:tc><w:tcPr><w:vMerge/></w:tcPr>{p('')}</w:tc>"
    inner = f"<w:tc>{table(['Phone', '0551234567'])}{p('')}</w:tc>"
    body = table([wide], [down, "A"], [more, "B"], ["In", inner]) + p("After")
    _, out, _ = mask(package(tmp_path, body))
    rows = out.tables[0].rows
    assert rows[0].cells[0]._tc is rows[0].cells[1]._tc and rows[0].cells[0].text == "Wide"
    assert rows[1].cells[0]._tc is rows[2].cells[0]._tc and rows[1].cells[0].text == "Down"
    assert [c.text for c in rows[3].cells[1].tables[0].rows[0].cells] == ["Phone", HIDDEN]
    assert texts(out) == ["After"]


def test_arabic_keeps_its_direction_and_side(tmp_path):
    lines = [p("الدكتور خالد الحربي راجع الملف"), p("Plain text")]
    lines.append(p("ملف", style='<w:bidi/><w:jc w:val="center"/>'))
    body = "".join(lines) + table(["القسم", "الجراحة"], before="<w:bidiVisual/>")
    _, out, _ = mask(package(tmp_path, body))
    assert texts(out) == [f"الدكتور {HIDDEN} راجع الملف", "Plain text", "ملف"]
    assert ["<w:bidi/>" in q._p.xml for q in out.paragraphs] == [True, False, True]
    assert [run.font.rtl for q in out.paragraphs for run in q.runs] == [True, None, True]
    assert out.paragraphs[2].alignment == 1 and "<w:bidiVisual/>" in out.tables[0]._tbl.xml


def test_page_size_of_each_section(tmp_path):
    size = '<w:sectPr><w:pgSz w:w="{}" w:h="{}"/><w:pgMar w:left="700" w:right="{}"/></w:sectPr>'
    body = p("Upright", style=size.format(11906, 16838, 700)) + p("Wide")
    _, out, _ = mask(package(tmp_path, body + size.format(16838, 11906, 999999)))
    first, second = out.sections
    assert (first.page_width.twips, first.page_height.twips) == (11906, 16838)
    assert (second.page_width.twips, second.orientation) == (16838, 1)
    assert first.left_margin.twips == 700 and second.right_margin.twips == 7200


def test_names_beside_and_below_their_label(tmp_path):
    form = table(
        ["Patient Name", "خالد سعد الحربي", "اسم المريض"],
        ["Doctor", "Sara Ali", "الطبيب"],
        ["Ward", "Surgery", "القسم"],
    )
    people = table(
        ["No", "Patient Name", "Result"], ["1", "John Smith", "Normal"], ["2", "Mary Jones", "High"]
    )
    medicines = table(["Name", "Dose"], ["Panadol", "2 tablets"])
    above = (
        p("Patient Name")
        + p("Omar Farouk")
        + p("The visit went well")
        + p("Doctor:")
        + table(["Lina Haddad"])
    )
    source = package(tmp_path, form + p("") + people + p("") + medicines + above + p("End"))
    _, out, _ = mask(source)
    cells = [[[c.text for c in row.cells] for row in t.rows] for t in out.tables]
    assert cells == [
        [
            ["Patient Name", HIDDEN, "اسم المريض"],
            ["Doctor", HIDDEN, "الطبيب"],
            ["Ward", "Surgery", "القسم"],
        ],
        [["No", "Patient Name", "Result"], ["1", HIDDEN, "Normal"], ["2", HIDDEN, "High"]],
        [["Name", "Dose"], ["Panadol", "2 tablets"]],
        [[HIDDEN]],
    ]
    assert texts(out)[2:] == ["Patient Name", HIDDEN, "The visit went well", "Doctor:", "End"]


def test_only_masked_text_is_copied(tmp_path):
    source = package(
        tmp_path,
        p("Shown", '<w:bookmarkStart w:id="1" w:name="private"/>')
        + p("<w:del><w:r><w:t>private</w:t></w:r></w:del>"),
        comments=p("private remark"),
        glossary=p("private draft"),
    )
    _, out, everything = mask(source)
    assert texts(out) == ["Shown", ""] and "remark" not in everything


def test_clear_reasons_for_word_files_that_are_refused(tmp_path):
    def refuse(source, code, words):
        with pytest.raises(DocumentError) as error:
            mask_file(source, tmp_path / "out.docx")
        assert str(error.value) == code and words in error.value.message
        assert not (tmp_path / "out.docx").exists()

    old = tmp_path / "old.docx"
    old.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + bytes(600))
    refuse(old, "invalid_document", "old Office file")
    old.write_bytes(old.read_bytes() + "EncryptedPackage".encode("utf-16-le"))
    refuse(old, "invalid_document", "password")
    old.write_bytes(b"plain text")
    refuse(old, "invalid_document", "type does not match")
    refuse(package(tmp_path, '<w:altChunk r:id="x"/>'), "unsupported_object", "another document")
    unknown = f"<w:unknown>{p('text')}</w:unknown>"
    refuse(package(tmp_path, unknown), "unsupported_layout", "layout")
    refuse(
        package(tmp_path, p(field(" PAGE ", "1").rsplit("<w:r>", 1)[0])),
        "unsupported_layout",
        "field",
    )
    refuse(package(tmp_path, p("password: synthetic-example")), "policy_blocked", "password")
    refuse(package(tmp_path, table(*[["x"] * 60] * 90)), "document_limit", "5,000 cells")
