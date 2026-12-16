"""Arabic name rules on colloquial hospital feedback (fix released in 0.2.0).

Every sentence is synthetic. The cases follow a report from a project that masks patient
comments with ``Masker(keep=["LOCATION", "ORGANIZATION"])``.
"""

import pytest

from cloakix import Masker


@pytest.fixture(scope="module")
def rules() -> Masker:
    return Masker(ner=False, keep=["LOCATION", "ORGANIZATION"])


def names(masker: Masker, text: str) -> list[str]:
    return [text[e.start : e.end] for e in masker.analyze(text) if e.type == "PERSON"]


@pytest.mark.parametrize(
    "text",
    [
        # Verbs after a title or a relative.
        "كانت والدتي تتألم طوال الليل",
        "الممرضة اخبرتني ان الموعد تغير",
        "الممرضه تنادي علي الرقم بصوت عالي",
        "الدكتور يتمتع بأخلاق عالية",
        "الدكتورة طمنتني على حالتي",
        "الدكتور بيشرح كويس",
        "الممرضة بتيجي كل ساعة تشوف الحرارة",
        "الدكتور هيكتبلك العلاج",
        "الطبيب حكالي كل شي",
        # A preposition attached to an ordinary word.
        "رفض الدكتور بحجة سياسة المستشفى",
        "ليس من المناسب الضغط على الدكتور بالمواعيد",
        "تم تحويلي للدكتور لمعالجة المشكلة",
        # Participles, adjectives, adverbs, numbers and nouns.
        "الدكتور المتواجد بالعيادة ممتاز",
        "كان الطبيب مستعجل جدا",
        "زوجي قادم في الطريق",
        "ابني حاليا في العناية المركزة",
        "جاءت الممرضة ثلاث مرات",
        "الدكتور الأخير ما فهم مشكلتي",
        "الدكتور العبقري الوحيد في القسم",
        "الدكتور عطاني اجازه يومين",
        "الممرضة جابت ملابس نظيفة",
        "الدكتور كتب تقرير مفصل",
        "قدمت على الدكتور شكوى رسمية",
        "الدكتور رايح يشوف حالة ثانية",
        "الدكتور اثناء الكشف كان لطيف",
        "الدكتورة مساء امس ردت",
        # Relatives and job nouns without a name.
        "والدي تعب فجأة بالليل",
        "زوجتي حامل بالشهر السابع",
        "ابني موفق في دراسته",
        "الموظف ما رد على اتصالي",
        "فني الاشعة تأخر علينا",
        # A sign-off without a name.
        "ارجو الرد بسرعة، اخوكم المراجع",
        "تحياتي لكم اخوكم من الرياض",
    ],
)
def test_ordinary_words_after_titles_are_not_names(rules: Masker, text: str) -> None:
    assert names(rules, text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("الدكتور منير ممتاز", ["منير"]),
        ("شكرا للدكتورة سلمى على اهتمامها", ["سلمى"]),
        ("الدكتور مالك شرح العلاج بوضوح", ["مالك"]),
        ("الدكتورة مشاعل تستاهل كل خير", ["مشاعل"]),
        ("الدكتور القحطاني كان متفهم", ["القحطاني"]),
        ("الدكتور صخر الدوسري متفهم", ["صخر الدوسري"]),
        ("الممرضة جوري خدومة", ["جوري"]),
        ("الدكتورة تيماء شرحت لي كل شي", ["تيماء"]),
        ("الممرض راجيش اهتم بأبوي طول الليل", ["راجيش"]),
        # Relatives and job nouns before a given name.
        ("ابني فهد تعب كثير", ["فهد"]),
        ("والدتي فاطمة تنومت اسبوع", ["فاطمة"]),
        ("موظف طلال في مكتب الدخول مؤدب جدا", ["طلال"]),
        ("موظفة الاستقبال هيفاء ساعدتني", ["هيفاء"]),
        ("المشرفة نورة حلت المشكلة", ["نورة"]),
        ("الأخت جواهر في التمريض ممتازة", ["جواهر"]),
        # Names joined by "و" or "او".
        ("اشكر الدكتورة رهف او غالية على اهتمامها", ["رهف", "غالية"]),
        ("الممرضات جيني و ماريا ممتازات", ["جيني", "ماريا"]),
        ("الدكتور خالد وسارة من التمريض تعاملهم راقي", ["خالد", "سارة"]),
        # A given name before a department.
        ("كذلك أسيل في قسم الاشعة كانت لطيفة", ["أسيل"]),
        ("سارة من الاستقبال ردت بسرعة", ["سارة"]),
        # A signature at the end.
        ("شكرا لكم جميعا اخوكم من الجزائر رابح حمودي", ["رابح حمودي"]),
        ("شكرا لكم اختكم من الدمام ام خالد", ["ام خالد"]),
        ("مع خالص الشكر، المريض من جدة عادل الزهراني", ["عادل الزهراني"]),
    ],
)
def test_names_are_still_found(rules: Masker, text: str, expected: list[str]) -> None:
    assert names(rules, text) == expected


def test_known_name_scores_above_unknown_name(rules: Masker) -> None:
    def score(text: str) -> float:
        return next(e.score for e in rules.analyze(text) if e.type == "PERSON")

    assert score("الدكتورة مشاعل ممتازة") >= 0.85
    # A name that is also a word ("منير" = bright) scores lower, an unknown name lower still.
    assert 0.6 <= score("الدكتور منير ممتاز") < 0.85
    assert 0.5 <= score("الدكتور صخر ممتاز") < 0.6


def test_title_inside_organization_name_is_not_a_person(rules: Masker) -> None:
    assert names(rules, "راجعت مستشفى الشيخ خليفة بن زايد امس") == []
    # A doctor's title after "مستشفى" still marks a person: masking is the safe choice.
    assert names(rules, "راجعت مستشفى الدكتور سليمان امس") == ["سليمان"]
    # A doctor inside a clinic name is still a person.
    assert names(rules, "عيادة الدكتور خالد بالمجمع ممتازة") == ["خالد"]


def test_benchmark_title_rule_precision() -> None:
    from benchmarks.names_ar import evaluate

    result = evaluate(Masker(ner=False, keep=["LOCATION", "ORGANIZATION"]))
    title = result["recognizers"]["person_title_ar"]
    assert title["precision"] >= 0.8
    assert title["recall"] >= 0.75
    assert result["totals"].get("wrongly masked", 0) <= 2


# --- model cases --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def models() -> Masker:
    pytest.importorskip("transformers")
    return Masker(ner=True, keep=["LOCATION", "ORGANIZATION"]).load()


@pytest.mark.ner
@pytest.mark.parametrize(
    "text, expected",
    [
        # The hospital name is an organization; the word after it is not part of a name.
        (
            "مستشفى الشيخ خليفه بن زايد التقنيات الموجوده حديثة",
            "مستشفى الشيخ خليفه بن زايد التقنيات الموجوده حديثة",
        ),
        (
            "مستشفى الشيخ خليفة بن زايد الأجهزة الموجودة حديثة",
            "مستشفى الشيخ خليفة بن زايد الأجهزة الموجودة حديثة",
        ),
        ("مستشفى الملك فهد تعامله راقي", "مستشفى الملك فهد تعامله راقي"),
        # Public figures have their own type: masked by default, kept on request.
        ("شكرا لولي العهد الامير محمد بن سلمان", "شكرا لولي العهد الامير <PUBLIC_FIGURE_1>"),
        # A lower-case Latin name inside Arabic text.
        (
            "تم رفع الطلب لـ lina saleh من قسم التأمين",
            "تم رفع الطلب لـ <PERSON_1> من قسم التأمين",
        ),
        ("حولتني الى ياسر العمري وهو الطبيب المسؤول", "حولتني الى <PERSON_1> وهو الطبيب المسؤول"),
        ("الدكتورة تيماء شرحت لي كل شي", "الدكتورة <PERSON_1> شرحت لي كل شي"),
        # Known gap: a rare name that is also a word ("يقين" = certainty) and starts like a verb.
        pytest.param(
            "الدكتورة يقين ممتازة",
            "الدكتورة <PERSON_1> ممتازة",
            marks=pytest.mark.xfail(reason="rare name that looks like a verb", strict=True),
        ),
    ],
)
def test_model_cases(models: Masker, text: str, expected: str) -> None:
    assert models.mask(text).text == expected


@pytest.mark.ner
def test_public_figure_can_be_kept() -> None:
    pytest.importorskip("transformers")
    keep = Masker(ner=True, keep=["LOCATION", "ORGANIZATION", "PUBLIC_FIGURE"])
    text = "شكرا لولي العهد الامير محمد بن سلمان"
    assert keep.mask(text).text == text


@pytest.mark.ner
@pytest.mark.parametrize(
    "text",
    [
        "سويت x-ray وطلع سليم",
        "الموظف قال لي follow up بعد اسبوع",
        "حجزت عن طريق app المستشفى",
    ],
)
def test_lowercase_english_words_inside_arabic_are_kept(models: Masker, text: str) -> None:
    assert models.mask(text).text == text
