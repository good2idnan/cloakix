"""PDF pages as Word and browsers write them: wrapped values, tables, columns and hidden text."""

import pytest

from cloakix.documents import DocumentError, mask_file

pytest.importorskip("reportlab")
pytest.importorskip("fpdf")
pdfium = pytest.importorskip("pypdfium2")
pypdf = pytest.importorskip("pypdf")

from reportlab.pdfgen.canvas import Canvas  # noqa: E402

from cloakix.documents.pdf_text import build_rows, read_page  # noqa: E402

HIDDEN = "[REDACTED]"
FILL = "The team reviewed the plan and agreed"


def write(folder, lines, size=(612, 792), prepare=None, name="in.pdf"):
    """Lines are (x, y from the top, text). ``prepare`` draws before the text."""
    path = folder / name
    canvas = Canvas(str(path), pagesize=size)
    if prepare:
        prepare(canvas)
    canvas.setFont("Helvetica", 11)
    for x, y, text in lines:
        canvas.drawString(x, size[1] - y, text)
    canvas.save()
    return path


def rows(path):
    document = pdfium.PdfDocument(path)
    try:
        return [
            " | ".join(line.text for line in row)
            for page in document
            for row in build_rows(read_page(page))
        ]
    finally:
        document.close()


def mask(source, **options):
    options.setdefault("preserve_formatting", True)
    target = source.with_name("out.pdf")
    target.unlink(missing_ok=True)
    result = mask_file(source, target, **options)
    return result, rows(target)


@pytest.mark.parametrize("keep", [True, False])
@pytest.mark.parametrize(
    "first,second,private",
    [
        ("write to nora.al-", "mansoori@example.org today", "nora mansoori example"),
        ("write to nora.al-mansoori@", "example.org today", "nora mansoori example"),
        ("write to nora.al-mansoori@exam", "ple.org today", "nora mansoori exam ple.org"),
        ("call +971 50", "123 4567 today", "971 123 4567"),
        ("call +971 50 123", "4567 today", "971 123 4567"),
        ("see Dr. Sara", "Al-Qahtani today", "Sara Qahtani"),
        ("open https://portal.example.org/patient/", "78451 today", "portal patient 78451"),
        ("IBAN AE07 0331 2345", "6789 0123 456 today", "AE07 0331 6789 0123"),
    ],
)
def test_values_that_wrap_are_masked_on_both_lines(tmp_path, keep, first, second, private):
    edge = 560
    canvas = Canvas("unused.pdf")
    x = edge - canvas.stringWidth(f"{FILL} {first}", "Helvetica", 11)
    lines = [(x, 100, f"{FILL} {first}"), (x, 114, second), (x, 128, "and closed the case.")]
    result, text = mask(write(tmp_path, lines), preserve_formatting=keep)
    assert not [part for part in private.split() if part in " ".join(text)]
    assert text[0].startswith(FILL) and text[0].endswith(HIDDEN)
    assert text[1] == HIDDEN + " today" and text[2] == "and closed the case."
    assert result.replacements and result.records == 1


def test_a_name_can_start_on_the_line_after_its_title(tmp_path):
    lines = [(60, 100, f"{FILL} with Dr."), (60, 114, "Sara Al-Qahtani today")]
    assert mask(write(tmp_path, lines))[1] == [f"{FILL} with Dr.", f"{HIDDEN} today"]


def test_a_label_and_its_value_in_two_cells(tmp_path):
    lines = [
        (60, 100, "Patient name:"),
        (300, 100, "John Smith"),
        (60, 116, "Ward"),
        (300, 116, "B"),
    ]
    assert mask(write(tmp_path, lines))[1] == [f"Patient name: | {HIDDEN}", "Ward | B"]


def test_table_cells_stay_apart_and_titles_stay_visible(tmp_path):
    titles, columns = ["Name", "Phone", "MRN", "Email"], [60, 200, 330, 420]
    people = [
        ["Dr. Sara Ahmed", "0551234567", "778812", "sara@example.org"],
        ["Dr. John Smith", "0559998877", "445566", "john@example.org"],
    ]
    table = [titles, *people]
    lines = [
        (x, 100 + 16 * n, t)
        for n, row in enumerate(table)
        for x, t in zip(columns, row, strict=True)
    ]
    result, text = mask(write(tmp_path, lines))
    assert text == [" | ".join(titles)] + [f"Dr. {HIDDEN} | {HIDDEN} | {HIDDEN} | {HIDDEN}"] * 2
    assert result.replacements == 8


def test_a_value_broken_inside_a_narrow_cell(tmp_path):
    cells = [
        (60, ["john.smith.s", "econd@exa", "mple.org"]),
        (140, ["AE0703312", "345678901", "23456"]),
        (220, ["Kept text", "in this", "cell"]),
    ]
    lines = [(x, 100 + 13 * n, t) for x, parts in cells for n, t in enumerate(parts)]
    _, text = mask(write(tmp_path, lines))
    assert text == [f"{HIDDEN} | {HIDDEN} | {t}" for t in ("Kept text", "in this", "cell")]


def test_two_columns_are_read_one_after_the_other(tmp_path):
    left = [
        "Please write to the nurse at",
        "nora@example.org or call the",
        "clinic before noon today.",
    ]
    right = [
        "The report was sent to Dr. Ali",
        "Hassan on Monday and the",
        "answer came one day later.",
    ]
    lines = [(60, 100 + 14 * n, t) for n, t in enumerate(left)]
    lines += [(320, 100 + 14 * n, t) for n, t in enumerate(right)]
    _, text = mask(write(tmp_path, lines))
    assert text == [
        f"Please write to the nurse at | The report was sent to Dr. {HIDDEN}",
        f"{HIDDEN} or call the | {HIDDEN} on Monday and the",
        "clinic before noon today. | answer came one day later.",
    ]


def test_letter_spacing_and_words_without_space_characters(tmp_path):
    def spaced(canvas):
        canvas.saveState()
        text = canvas.beginText(60, 700)
        text.setFont("Helvetica", 11)
        text.setCharSpace(4)
        text.textLine("Call 0551234567 today")
        canvas.drawText(text)
        canvas.restoreState()
        x = 60
        for word in ("Write", "to", "nora@example.org", "now"):  # placed word by word
            canvas.setFont("Helvetica", 11)
            canvas.drawString(x, 660, word)
            x += canvas.stringWidth(word, "Helvetica", 11) + 2.8

    _, text = mask(write(tmp_path, [], prepare=spaced))
    assert text == [f"Call {HIDDEN} today", f"Write to {HIDDEN} now"]


def test_text_printed_on_a_dotted_or_underlined_blank(tmp_path):
    lines = [(60, 100, "Name:"), (95, 100, "." * 60), (110, 100, "John Smith")]
    lines += [(60, 130, "Phone:"), (99, 130, "_" * 28), (120, 130, "0551234567")]
    assert mask(write(tmp_path, lines))[1] == [f"Name: | {HIDDEN}", f"Phone: | {HIDDEN}"]
    contents = [(60, 100, "Chapter 1 " + "." * 60 + " 5")]
    assert mask(write(tmp_path, contents))[1] == [contents[0][2]]


@pytest.mark.parametrize("shift", [0, 0.3, 1.5])
def test_text_drawn_twice_to_look_bold(tmp_path, shift):
    lines = [(60 + d, 100 + d / 2, "Patient John Smith") for d in (0, shift)]
    result, text = mask(write(tmp_path, [*lines, (60, 130, "Second line")]))
    assert text == [f"Patient {HIDDEN}", "Second line"] and result.replacements == 1


@pytest.mark.parametrize("keep", [True, False])
def test_the_same_long_remark_in_neighbouring_rows(tmp_path, keep):
    # PDFium takes such rows for text that was drawn twice and leaves them out.
    remark = "The nurse called the family and explained the next steps in detail."

    def shared(canvas):
        canvas.beginForm("part")
        canvas.setFont("Helvetica", 11)
        for n in range(3):
            canvas.drawString(10, 60 - 14 * n, f"{remark} Call 0551234567.")
        canvas.endForm()
        canvas.translate(40, 400)
        canvas.scale(0.9, 1.1)
        canvas.doForm("part")
        canvas.scale(1 / 0.9, 1 / 1.1)
        canvas.translate(-40, -400)

    rows_of_cells = [
        (x, 100 + 14 * n, t) for n in range(8) for x, t in ((60, str(n)), (90, remark))
    ]
    result, text = mask(write(tmp_path, rows_of_cells, prepare=shared), preserve_formatting=keep)
    assert text == [f"{n} | {remark}" for n in range(8)] + [f"{remark} Call {HIDDEN}."] * 3
    assert result.replacements == 3


def test_boxes_lines_and_links_are_allowed_but_not_copied(tmp_path):
    def decorate(canvas):
        canvas.rect(50, 640, 300, 60)
        canvas.setFillColorRGB(0.9, 0.9, 1)
        canvas.rect(60, 650, 200, 20, fill=1)
        canvas.setFillColorRGB(0, 0, 0)
        canvas.linkURL("mailto:nora@example.org", (60, 650, 200, 670))

    source = write(tmp_path, [(70, 136, "Write to the clinic")], prepare=decorate)
    assert mask(source)[1] == ["Write to the clinic"]
    page = pypdf.PdfReader(tmp_path / "out.pdf").pages[0]
    assert "/Annots" not in page and b" re" not in page.get_contents().get_data()


def test_text_that_nobody_can_see_is_left_out(tmp_path):
    def secret(canvas):
        canvas.setFont("Helvetica", 11)
        canvas.saveState()
        canvas.setFillColorRGB(1, 1, 1)
        canvas.drawString(60, 700, "white note")
        canvas.restoreState()
        canvas.drawString(60, 660, "covered note")
        canvas.saveState()
        canvas.setFillColorRGB(1, 1, 1)
        canvas.rect(50, 650, 200, 30, fill=1, stroke=0)
        canvas.restoreState()
        canvas.saveState()
        clip = canvas.beginPath()
        clip.rect(400, 100, 10, 10)
        canvas.clipPath(clip, stroke=0)
        canvas.drawString(60, 620, "clipped note")
        canvas.restoreState()
        canvas.saveState()
        ghost = canvas.beginText(60, 580)
        ghost.setTextRenderMode(3)
        ghost.textLine("invisible note")
        canvas.drawText(ghost)
        canvas.restoreState()
        canvas.drawString(60, -40, "note below the page")

    assert mask(write(tmp_path, [(60, 300, "Shown text")], prepare=secret))[1] == ["Shown text"]


def test_text_in_a_hidden_layer_is_left_out(tmp_path):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

    source = write(tmp_path, [(60, 100, "Shown text"), (60, 130, "layer note")])
    writer = pypdf.PdfWriter(clone_from=source)
    page = writer.pages[0]
    layer = writer._add_object(
        DictionaryObject(
            {NameObject("/Type"): NameObject("/OCG"), NameObject("/Name"): TextStringObject("x")}
        )
    )
    page["/Resources"][NameObject("/Properties")] = DictionaryObject({NameObject("/L"): layer})
    writer.root_object[NameObject("/OCProperties")] = DictionaryObject(
        {
            NameObject("/OCGs"): ArrayObject([layer]),
            NameObject("/D"): DictionaryObject({NameObject("/OFF"): ArrayObject([layer])}),
        }
    )
    content = page.get_contents()
    data = content.get_data()
    at = data.index(b"BT", data.index(b"Shown"))
    content.set_data(data[:at] + b"/OC /L BDC " + data[at:] + b" EMC")
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(source)
    assert mask(source)[1] == ["Shown text"]


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_rotated_pages_keep_their_view(tmp_path, angle):
    source = write(tmp_path, [(60, 100, "Call 0551234567 today"), (60, 130, "Second line")])
    page = pypdf.PdfWriter(clone_from=source)
    page.pages[0].rotate(angle)
    upright = {90: (0, 1, -1, 0, 792, 0), 180: (-1, 0, 0, -1, 612, 792), 270: (0, -1, 1, 0, 0, 612)}
    page.pages[0].add_transformation(upright[angle], expand=False)
    if angle != 180:
        page.pages[0].mediabox.upper_right = (792, 612)
    page.write(source)
    assert mask(source)[1] == [f"Call {HIDDEN} today", "Second line"]


def arabic(folder, cells):
    """Write lines in both languages. Cells are (left, right, y from the top, text)."""
    from cloakix.documents.pdf_layout import PageWriter
    from cloakix.documents.pdf_text import Line, Span, direction

    writer = PageWriter()
    lines = {}
    for left, right, y, text in cells:
        kinds = [direction(ch) for ch in text]
        rtl = kinds.count("R") > kinds.count("L")
        lines.setdefault(y, []).append(Line(left, right, y, 11, [Span(text, y, 11)], rtl=rtl))
    try:
        writer.add_page((612, 792), list(lines.values()))
    except DocumentError as error:
        assert str(error) == "font_required"
        pytest.skip("no Arabic font")
    source = folder / "in.pdf"
    source.write_bytes(writer.finish())
    return source


def test_arabic_lines_keep_their_order(tmp_path):
    texts = ["الدكتور خالد الحربي راجع الملف", "الاتصال على 0551234567 قبل الموعد", "شكرا لكم"]
    source = arabic(tmp_path, [(300, 550, 100 + 30 * n, t) for n, t in enumerate(texts)])
    assert rows(source) == texts
    for keep in (True, False):
        assert mask(source, preserve_formatting=keep)[1] == [
            f"الدكتور {HIDDEN} راجع الملف",
            f"الاتصال على {HIDDEN} قبل الموعد",
            "شكرا لكم",
        ]


@pytest.mark.parametrize("keep", [True, False])
def test_brackets_and_smileys_in_arabic_lines_do_not_turn_around(tmp_path, keep):
    texts = [
        "انتظرت ساعتين :(",
        "خدمة ممتازة :)",
        "العمر > 18 سنة",
        "النتيجة < 5 حسب التقرير",
        "راجعت قسم الطوارئ (الدور الأول) أمس",
        "راجعت وحدة Unit (ICU) أمس",
        "The clinic (العيادة) was closed",
    ]
    source = arabic(tmp_path, [(300, 550, 80 + 24 * n, t) for n, t in enumerate(texts)])
    assert rows(source) == texts
    assert mask(source, preserve_formatting=keep)[1] == texts


@pytest.mark.parametrize("colon", ["", ":"])
def test_forms_with_a_label_in_each_language(tmp_path, colon):
    people = [("Patient Name", "خالد سعد الحربي", "اسم المريض"), ("Doctor", "Sara Ali", "الطبيب")]
    cells = []
    for n, (first, value, last) in enumerate(people):
        y = 100 + 24 * n
        cells += [(60, 140, y, first + colon), (250, 340, y, value), (470, 540, y, last + colon)]
    cells += [(60, 140, 148, "Ward" + colon), (250, 340, 148, "Surgery"), (470, 540, 148, "القسم")]
    _, text = mask(arabic(tmp_path, cells))
    assert [row.split(" | ")[1] for row in text] == [HIDDEN, HIDDEN, "Surgery"]
    assert [row.split(" | ")[0] for row in text] == [
        t + colon for t in ("Patient Name", "Doctor", "Ward")
    ]


def test_lists_of_people_and_of_other_things(tmp_path):
    def table(*lines):
        cells = [
            (60 + 130 * k, 100 + 18 * n, t)
            for n, row in enumerate(lines)
            for k, t in enumerate(row)
        ]
        return mask(write(tmp_path, cells))[1]

    assert table(
        ("Patient Name", "Doctor", "Result"),
        ("John Smith", "Omar Farouk", "Normal"),
        ("Mary Jones", "Lina Haddad", "High"),
    ) == [
        "Patient Name | Doctor | Result",
        f"{HIDDEN} | {HIDDEN} | Normal",
        f"{HIDDEN} | {HIDDEN} | High",
    ]
    medicines = [("Name", "Dose", "Times"), ("Panadol", "2 tablets", "daily")]
    assert table(*medicines) == [" | ".join(row) for row in medicines]


def test_a_label_above_its_value(tmp_path):
    lines = [
        (60, 100, "Patient Name"),
        (60, 114, "John Smith"),
        (260, 100, "Ward"),
        (260, 114, "Surgery"),
    ]
    lines += [(60, 160, "Doctor"), (60, 174, "Omar Farouk"), (60, 188, "The visit went well")]
    assert mask(write(tmp_path, lines))[1] == [
        "Patient Name | Ward",
        f"{HIDDEN} | Surgery",
        "Doctor",
        HIDDEN,
        "The visit went well",
    ]


def test_a_label_under_another_label_is_not_a_name(tmp_path):
    lines = [(60, 100, "Doctor:"), (200, 100, "Omar Farouk"), (60, 118, "Ward:"), (200, 118, "B")]
    assert mask(write(tmp_path, lines))[1] == [f"Doctor: | {HIDDEN}", "Ward: | B"]


def test_words_are_not_split_where_one_edge_matches_by_chance(tmp_path):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    end = 60 + stringWidth("Patient", "Helvetica", 11)
    lines = [(60, 100, "Patient"), (end + 3, 100, "form")]  # no space character between them
    lines += [(end - stringWidth("Phone", "Helvetica", 11), 120, "Phone")]
    lines += [(60, 300, "These words have ordinary spaces")]
    assert rows(write(tmp_path, lines)) == ["Patient form", "Phone", lines[-1][2]]


def test_two_names_in_one_labelled_cell(tmp_path):
    lines = [(60, 100, "Doctor"), (200, 100, "Omar Farouk, Dr. Lina Haddad"), (420, 100, "Ward 5")]
    _, text = mask(write(tmp_path, lines))
    assert "Omar" not in text[0] and "Haddad" not in text[0] and "Ward 5" in text[0]


def test_plain_mode_wraps_long_lines_and_continues_on_new_pages(tmp_path):
    words = [f"word{n % 10}" for n in range(200)]
    canvas_lines = [(40, 40 + 14 * n, " ".join(words)[:200]) for n in range(60)]
    source = write(tmp_path, canvas_lines, size=(1190, 1000))
    _, text = mask(source, preserve_formatting=False)
    pages = len(pypdf.PdfReader(tmp_path / "out.pdf").pages)
    assert pages > 1 and "".join(text).replace(" ", "") == "".join(rows(source)).replace(" ", "")


def test_pictures_leave_a_mark(tmp_path):
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    def logo(canvas):
        canvas.drawImage(ImageReader(Image.new("RGB", (90, 30), "#207a6c")), 60, 700, 120, 40)

    _, text = mask(write(tmp_path, [(60, 200, "Call 0551234567")], prepare=logo))
    assert text == ["[PICTURE REMOVED]", f"Call {HIDDEN}"]
    assert not pypdf.PdfReader(tmp_path / "out.pdf").pages[0].images


def test_numbers_below_each_other_are_separate_values(tmp_path):
    lines = [(60, 100 + 14 * n, t) for n, t in enumerate(["0551234567", "0559998877", "Done"])]
    result, text = mask(write(tmp_path, lines))
    assert text == [HIDDEN, HIDDEN, "Done"] and result.replacements == 2


def test_clear_reasons_for_files_that_are_refused(tmp_path):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

    def refuse(source, code, words):
        with pytest.raises(DocumentError) as error:
            mask(source)
        assert str(error.value) == code and words in error.value.message
        assert not (tmp_path / "out.pdf").exists()

    def change(edit):
        writer = pypdf.PdfWriter(clone_from=write(tmp_path, [(60, 100, "Text")]))
        edit(writer)
        writer.write(tmp_path / "in.pdf")
        return tmp_path / "in.pdf"

    def entry(**items):
        return DictionaryObject({NameObject("/" + k): v for k, v in items.items()})

    def script(writer):
        run = entry(S=NameObject("/JavaScript"), JS=TextStringObject("app.alert('x')"))
        writer.root_object[NameObject("/OpenAction")] = run

    def note(writer):
        kind = entry(Type=NameObject("/Annot"), Subtype=NameObject("/FreeText"))
        writer.pages[0][NameObject("/Annots")] = ArrayObject([kind])

    def form(writer):
        name = entry(FT=NameObject("/Tx"), T=TextStringObject("name"), V=TextStringObject("x"))
        writer.root_object[NameObject("/AcroForm")] = entry(Fields=ArrayObject([name]))

    def pages(writer):
        for _ in range(50):
            writer.add_blank_page(612, 792)

    def sideways(canvas):
        canvas.rotate(90)
        canvas.drawString(100, -100, "Sideways")

    refuse(change(lambda w: w.encrypt("synthetic")), "unsupported_pdf", "protected")
    refuse(change(lambda w: w.add_attachment("a.txt", b"x")), "unsupported_object", "attached")
    refuse(change(script), "unsupported_object", "script")
    refuse(change(note), "unsupported_object", "notes")
    refuse(change(form), "unsupported_object", "form fields")
    refuse(change(pages), "page_limit", "50 pages")
    refuse(write(tmp_path, [(60, 100, "A")], size=(3000, 3000)), "page_limit", "A2")
    refuse(write(tmp_path, [], prepare=sideways), "unsupported_layout", "sideways")
    over = [(60, 100, "Some words here"), (61.5, 100, "Other text there")]
    refuse(write(tmp_path, over), "ambiguous_text", "over other text")
    refuse(write(tmp_path, []), "unsupported_text", "no text")


def test_repeated_page_parts_count_towards_the_limit(tmp_path):
    from pypdf.generic import DecodedStreamObject, NameObject

    writer = pypdf.PdfWriter(clone_from=write(tmp_path, [(60, 100, "Text")]))
    part = DecodedStreamObject()
    part.set_data(b"0 0 m 1 1 l S\n" * 4000)
    part.update(
        {NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form")}
    )
    page = writer.pages[0]
    from pypdf.generic import ArrayObject, DictionaryObject, NumberObject

    part[NameObject("/BBox")] = ArrayObject([NumberObject(n) for n in (0, 0, 9, 9)])
    page["/Resources"][NameObject("/XObject")] = DictionaryObject(
        {NameObject("/P"): writer._add_object(part)}
    )
    content = page.get_contents()
    content.set_data(content.get_data() + b"/P Do " * 200)
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(tmp_path / "in.pdf")
    with pytest.raises(DocumentError, match="document_limit"):
        mask(tmp_path / "in.pdf")
