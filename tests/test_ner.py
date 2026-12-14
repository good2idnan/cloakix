"""Model tests: download ~870 MB on first run. Run with ``pytest -m ner``."""

import pytest

from cloakix import Masker

pytestmark = pytest.mark.ner


@pytest.fixture(scope="module")
def ner_masker() -> Masker:
    pytest.importorskip("transformers")
    return Masker(ner=True).load()


def test_arabic_name_without_title(ner_masker: Masker) -> None:
    text = "محمد صالح طلب مني أتواصل معكم"
    types = [(e.type, text[e.start : e.end]) for e in ner_masker.analyze(text)]
    assert ("PERSON", "محمد صالح") in types


def test_arabic_relative_and_city(ner_masker: Masker) -> None:
    result = ner_masker.mask("زرت المستشفى مع أخي فهد السبيعي في الرياض")
    assert result.text == "زرت المستشفى مع أخي <PERSON_1> في <LOCATION_1>"


@pytest.mark.parametrize(
    "text, expected",
    [
        # The ID number is masked, the word "Iqama" in front of it is not.
        (
            "New employee Sara Al-Qahtani, Iqama 2012345670, mobile 0559998877",
            "New employee <PERSON_1>, Iqama <NATIONAL_ID_1>, mobile <PHONE_1>",
        ),
        ("I waited 45 minutes in the ER", "I waited 45 minutes in the ER"),
        ("Emirates ID 784-1990-1234567-6", "Emirates ID <NATIONAL_ID_1>"),
        ("مستشفى الملك فهد تعامله راقي", "مستشفى الملك فهد تعامله راقي"),
    ],
)
def test_model_does_not_mask_labels_and_common_words(
    ner_masker: Masker, text: str, expected: str
) -> None:
    assert ner_masker.mask(text).text == expected


def test_english_name_and_city(ner_masker: Masker) -> None:
    result = ner_masker.mask("I came with John Smith from Dubai.")
    assert result.text == "I came with <PERSON_1> from <LOCATION_1>."


def test_model_windows_and_document_order(ner_masker: Masker) -> None:
    texts = [
        "the " * 506 + "I came with John Smith from Dubai.",
        "the " * 620 + "I came with Mary Jones from Dubai.",
        "اسمي محمد العلي",
        "",
    ]
    results = ner_masker.mask_batch(texts)
    assert [r.text for r in results] == [ner_masker.mask(t).text for t in texts]
    for text, result, name in zip(
        texts[:2], results[:2], ["John Smith", "Mary Jones"], strict=True
    ):
        assert name in [text[e.start : e.end] for e in result.entities if e.type == "PERSON"]
        assert name not in result.text


def test_loading_does_not_download_unpinned_weights(monkeypatch: pytest.MonkeyPatch) -> None:
    """transformers would otherwise fetch a converted copy from an unmerged Hub pull request."""
    pytest.importorskip("transformers")
    import os

    import transformers.modeling_utils as modeling_utils

    from cloakix.languages import LANGUAGES
    from cloakix.ner.transformers_ner import TransformersNerRecognizer

    calls: list[object] = []
    monkeypatch.setattr(modeling_utils, "auto_conversion", lambda *a, **k: calls.append(a))
    monkeypatch.delenv("DISABLE_SAFETENSORS_CONVERSION", raising=False)
    spec = LANGUAGES["ar"].ner_model
    assert spec is not None
    TransformersNerRecognizer(spec).load()
    assert calls == []
    assert "DISABLE_SAFETENSORS_CONVERSION" not in os.environ  # caller's environment restored


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ابني فهد تعب كثير", "ابني <PERSON_1> تعب كثير"),
        ("thanks dr ahmed and nurse fatma", "thanks dr <PERSON_1> and nurse <PERSON_2>"),
        # "المريض" is usually the common noun "the patient": the next word is kept.
        ("يتركون المريض بدون اهتمام", "يتركون المريض بدون اهتمام"),
        ("احترام المريض وخصوصيته مهمة", "احترام المريض وخصوصيته مهمة"),
        ("المريض متعب جدا من الانتظار", "المريض متعب جدا من الانتظار"),
        ("مافي احترام للمريض جوالي 0551234567", "مافي احترام للمريض جوالي <PHONE_1>"),
        ("اسم المريض محمد علي", "اسم المريض <PERSON_1>"),
        ("المريضة نورة طاحت", "المريضة <PERSON_1> طاحت"),
        ("المريضة جواهر طاحت", "المريضة <PERSON_1> طاحت"),
        ("patient Ahmed fell", "patient <PERSON_1> fell"),
        # "على" (on) folds like the name "علي"; "لطيفة" is both "kind" and a name.
        ("الدكتور على طول ما يرد", "الدكتور على طول ما يرد"),
        ("الدكتور محمد على طول ما يرد", "الدكتور <PERSON_1> على طول ما يرد"),
        ("اسم المريض على الملف غلط", "اسم المريض على الملف غلط"),
        ("الممرضة لطيفة جدا", "الممرضة لطيفة جدا"),
        ("اسمها لطيفة", "اسمها <PERSON_1>"),
        # The Arabic model tags "علي ممتاز" / "وليد ممتاز": the opinion word is trimmed (0.1.5).
        ("الدكتور علي ممتاز", "الدكتور <PERSON_1> ممتاز"),
        ("الدكتور علي ممتاز جدا", "الدكتور <PERSON_1> ممتاز جدا"),
        ("الدكتور وليد ممتاز", "الدكتور <PERSON_1> ممتاز"),
        ("الدكتورة نورة زينة وايد", "الدكتورة <PERSON_1> زينة وايد"),
        ("الممرضة نورة سيئة", "الممرضة <PERSON_1> سيئة"),
        ("الله يعطيهم العافية", "الله يعطيهم العافية"),
    ],
)
def test_name_boundaries_with_models(ner_masker: Masker, text: str, expected: str) -> None:
    assert ner_masker.mask(text).text == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        # The English model tags "God", "Allah", "Inshallah" and "Im" as people (0.1.5).
        ("thank God and Allah bless the nurses", "thank God and Allah bless the nurses"),
        (
            "Excellent service. Thanks Allah. Recommended.",
            "Excellent service. Thanks Allah. Recommended.",
        ),
        ("Inshallah next time better", "Inshallah next time better"),
        ("Alhamdulillah everything good", "Alhamdulillah everything good"),
        ("Im Ahmed's father", "Im <PERSON_1>'s father"),
        ("the nurse didn't give me the medicine because she was busy", None),
        ("doctor recommended surgery but it doesn't help", None),
        ("The Doctor Was Rude", None),
        ("Dr. Ahmed Was Rude And Late", "Dr. <PERSON_1> Was Rude And Late"),
        ("Dr. Said Al-Ghamdi explained everything", "Dr. <PERSON_1> explained everything"),
        ("Because of nurse Mary i felt better", "Because of nurse <PERSON_1> i felt better"),
    ],
)
def test_english_common_words_with_models(
    ner_masker: Masker, text: str, expected: str | None
) -> None:
    assert ner_masker.mask(text).text == (text if expected is None else expected)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("اسمي محمد العلي 0 5 5 1 2 3 4 5 6 7", "اسمي <PERSON_1> <PHONE_1>"),
        ("شكرا لكم 05512 34567", "شكرا لكم <PHONE_1>"),
        ("شكرا لكم 5512 3456", "شكرا لكم <PHONE_1>"),
        ("شكرا لكم 55123456", "شكرا لكم <ID_NUMBER_1>"),
        ("الجرعة 1000.5 ملغ و 2 x 500mg", "الجرعة 1000.5 ملغ و 2 x 500mg"),
    ],
)
def test_grouped_phones_with_models(ner_masker: Masker, text: str, expected: str) -> None:
    assert ner_masker.mask(text).text == expected
