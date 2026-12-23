"""Names after the labels of a form, in either language, and dates beside record labels."""

import ast
from pathlib import Path

import pytest

import cloakix
from cloakix import Masker
from cloakix.documents import REASONS
from cloakix.recognizers.names import is_name_label

from conftest import found


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Patient Name: خالد سعد الحربي", ["خالد سعد الحربي"]),
        ("Patient Name John Smith", ["John Smith"]),
        ("PATIENT NAME: JOHN SMITH", ["JOHN SMITH"]),
        ("patient name : john smith", ["john smith"]),
        ("Patient's name: John Smith", ["John Smith"]),
        ("Name of patient: John Smith", ["John Smith"]),
        ("Surname: Smith", ["Smith"]),
        ("Doctor: سارة أحمد القحطاني", ["سارة أحمد القحطاني"]),
        ("nurse نورة ممتازة", ["نورة"]),
        ("اسم المريض: John Smith", ["John Smith"]),
        ("الطبيب: Sara Al-Qahtani", ["Sara Al-Qahtani"]),
        ("شكرا للدكتورة Sara على المتابعة", ["Sara"]),
        ("الدكتور ahmed ممتاز", ["ahmed"]),
        ("الاسم: خالد الحربي", ["خالد الحربي"]),
        ("الاسم الكامل: عمر حداد", ["عمر حداد"]),
        ("اسم الطبيب: محمد العمري", ["محمد العمري"]),
        ("Patient Name / اسم المريض: خالد سعد", ["خالد سعد"]),
        ("اسم المريض / Patient Name: John Smith", ["John Smith"]),
        ("Patient Name: Omar Saeed Doctor: Sara Ali", ["Omar Saeed", "Sara Ali"]),
        ("Name: Dr. Sara Ahmed", ["Sara Ahmed"]),
        # Family names that look like other words count when they close the value.
        ("Doctor: عمر فاروق", ["عمر فاروق"]),
        ("اسم المريض: نادر فايز رشيد", ["نادر فايز رشيد"]),
        ("الطبيب المعالج: عمر فاروق رقم الملف: 778812", ["عمر فاروق"]),
        ("الطبيب: عمر فاروق، الجوال: 0551234567", ["عمر فاروق"]),
        ("الطبيب: عمر يشرح بهدوء", ["عمر"]),
        ("اسم المريض: خالد يعاني من صداع", ["خالد"]),
        ("الدكتور: خالد ممتاز", ["خالد"]),
    ],
)
def test_names_after_form_labels(masker: Masker, text: str, names: list[str]) -> None:
    assert [value for kind, value in found(masker, text) if kind == "PERSON"] == names


@pytest.mark.parametrize(
    "text",
    [
        "Patient Name",
        "Patient ID",
        "Doctor Status",
        "Patient Name Tag Missing",
        "the patient name was wrong",
        "family name spelling is wrong",
        "Patient Name: Unknown",
        "Doctor: Excellent, Nurse: good",
        "Doctor: ممتاز، Nurse: جيد",
        "الاسم غلط في الملف",
        "الاسم: مجهول",
        "اسم المريض مكتوب بشكل خاطئ",
        "ما اعرف اسم الدكتور بس ممتاز",
        "الدكتور very good",
        "دكتور ENT ممتاز",
        "الدكتور ICU ما رد",
        "عندي MS متعب جدا",
        "dr كان ممتاز",
        "nurse قالت انتظر",
        "miss الموعد مرتين",
    ],
)
def test_form_labels_without_a_name(masker: Masker, text: str) -> None:
    assert [value for kind, value in found(masker, text) if kind == "PERSON"] == []


def test_form_labels_are_not_names_in_other_languages() -> None:
    masker = Masker(languages=("de", "fr", "es", "ur-Latn"), ner=False)
    for text in ("Patient Name", "Patient Status", "Doctor Name:", "Patient ID"):
        assert found(masker, text) == []
    assert found(masker, "Patient Müller") == [("PERSON", "Müller")]


def test_cells_that_are_only_a_label() -> None:
    labels = [
        "Patient Name",
        "patient name:",
        "Name (الاسم)",
        "Doctor",
        "Patient Name / اسم المريض",
    ]
    labels += ["اسم المريض", "الاسم", "الطبيب:", "الاسم الكامل", "Patient Name\nاسم المريض"]
    others = [
        "Ward",
        "القسم",
        "Doctor visit",
        "Name of hospital",
        "Phone",
        "John",
        "",
        "Name " * 20,
    ]
    assert [text for text in labels + others if is_name_label(text)] == labels


@pytest.mark.parametrize(
    "label",
    ["appointment", "Invoice", "MRN", "file number", "insurance number", "رقم الملف", "الموعد"],
)
def test_a_date_beside_a_record_label_is_a_date(masker: Masker, label: str) -> None:
    for date in ("12/11/2026", "3-4-1990"):
        assert found(masker, f"{label}: {date}") == [("DATE", date)]


def test_record_numbers_keep_their_type(masker: Masker) -> None:
    assert found(masker, "MRN: 12-3456") == [("MRN", "12-3456")]
    assert found(masker, "رقم الملف: 778812") == [("MRN", "778812")]
    assert [kind for kind, _ in found(masker, "file 99/99/2026")] != ["DATE"]


def test_every_refusal_has_a_plain_reason() -> None:
    folder = Path(cloakix.__file__).parent / "documents"
    codes = set()
    for path in folder.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "DocumentError":
                codes |= {a.value for a in node.args[:1] if isinstance(a, ast.Constant)}
    assert len(codes) > 30 and codes <= REASONS.keys()
    assert all(text[0].isupper() and len(text) < 120 for text in REASONS.values())
