"""Regressions for uncued names and contextual non-name phrases."""

import pytest

from cloakix import Masker
from cloakix.segments import script_segments

CASES = [
    ("ur", "آج صبا اقبال ہسپتال گئیں۔", "صبا اقبال"),
    ("hi", "आज आदित्य जोशी आए थे।", "आदित्य जोशी"),
    ("hi", "अनन्या चौधरी की रिपोर्ट तैयार है।", "अनन्या चौधरी"),
    ("ur-Latn", "Aaj Nida Anwar ghar par hain.", "Nida Anwar"),
    ("ur-Latn", "Usman Javed ki report tayyar hai.", "Usman Javed"),
]


@pytest.mark.parametrize(
    "lang,text,name",
    [
        *CASES,
        ("ur", "سلام۔ کل عُمر احمد اسپتال گئے۔", "عُمر احمد"),
        ("hi", "कल नीरज कुमार सिंह ने फोन किया।", "नीरज कुमार सिंह"),
        ("hi", "धन्यवाद।\nआज प्रीति शर्मा अस्पताल आईं।", "प्रीति शर्मा"),
        ("ur-Latn", "aaj maria qureshi ne phone kiya.", "maria qureshi"),
        ("ur-Latn", "Uska naam farhan naqvi hai.", "farhan naqvi"),
        ("ur-Latn", "Kal Sara Khan ghar pe thi.", "Sara Khan"),
    ],
)
def test_context_names(lang, text, name):
    m = Masker(languages=[lang], regions=[], ner=False)
    res = m.mask(text, operator="redact")
    (entity,) = res.entities
    assert entity.type == "PERSON"
    assert text[entity.start : entity.end] == name
    assert res.text == text.replace(name, "[REDACTED]")


@pytest.mark.parametrize(
    "text",
    [
        "آج بہت سے لوگ ہسپتال گئے۔",
        "خون کی رپورٹ تیار ہے۔",
        "आज कुछ लोग अस्पताल गए।",
        "रक्त परीक्षण की रिपोर्ट तैयार है।",
        "नाम लिखें।",
        "Aaj kuch log ghar par hain.",
        "Test results ki report bhejo.",
        "Aapka naam kya hai?",
        "Naam likhen.",
        "Beema number",
        "Doctor kal aaye thay.",
        "आज कोई\nरवि आए थे।",
        "Aaj. Ghar par hain.",
    ],
)
def test_ordinary_context(text):
    m = Masker(languages=["ur", "en", "hi"], regions=[], ner=False)
    assert m.mask(text).text == text


@pytest.mark.parametrize(
    "text",
    [
        "Rabtay ke liye",
        "Naam likhen.",
        "Uska naam Anum hai.",
        "Aaj Huma Saeed ghar pe hain.",
        "Beema number",
    ],
)
def test_roman_routing_before_english(text):
    assert script_segments(text, ["en", "ur-Latn"])[0][2] == "ur-Latn"


def test_label_guard_has_context_and_preserves_values(monkeypatch):
    from cloakix import masker as module

    monkeypatch.setattr(module.importlib.util, "find_spec", lambda _: True)
    m = Masker(languages=["ur"], regions=[], multilingual_ner=True)
    (model,) = m._ner

    def predict(text):
        return [{"start": 0, "end": len(text), "score": 0.99, "entity_group": "PER"}]

    model._pipe = predict
    for text in ("Bima", "Kal Penn", "Naam", "بیمہ"):
        assert m.mask(text).text == "<PERSON_1>"
    assert m.mask("Rabtay ke liye Sara Khan").text == "Rabtay ke liye <PERSON_1>"
    assert m.mask("Naam likhein.").text == "Naam likhein."
    assert m.mask("Naam likhein.", known={"PERSON": ["Naam"]}).text == "<PERSON_1> likhein."


def test_location_conflict_requires_identical_active_subject(monkeypatch):
    from cloakix import masker as module

    monkeypatch.setattr(module.importlib.util, "find_spec", lambda _: True)
    text = "Aaj Sana Hamid hospital gayi."

    def mask(end, **kwargs):
        m = Masker(languages=["ur-Latn"], regions=[], multilingual_ner=True, **kwargs)
        (model,) = m._ner
        model._pipe = lambda _: [{"start": 4, "end": end, "score": 0.99, "entity_group": "LOC"}]
        return m.mask(text).text

    assert mask(14) == "Aaj <PERSON_1> hospital gayi."
    assert mask(14, entities=["LOCATION"]) == "Aaj <LOCATION_1> hospital gayi."
    assert mask(14, score_threshold=0.9) == "Aaj <LOCATION_1> hospital gayi."
    assert mask(23) == "Aaj <LOCATION_1> gayi."


@pytest.mark.ner
def test_real_subject_boundaries_and_labels():
    m = Masker(
        languages=["ur", "hi", "en", "ar", "fr", "de", "es"], regions=["pk"], multilingual_ner=True
    )
    texts = [s for _, s, _ in CASES] + [
        "Naam likhen.",
        "Rabtay ke liye +92 333 8613527",
        "Beema number WK-32918",
        "مریضہ کا نام مریم آصف ہے۔",
        "بیمہ کارڈ UV-71652",
    ]
    expected = [s.replace(name, "<PERSON_1>") for _, s, name in CASES] + [
        "Naam likhen.",
        "Rabtay ke liye <PHONE_1>",
        "Beema number <INSURANCE_NUMBER_1>",
        "مریضہ کا نام <PERSON_1> ہے۔",
        "بیمہ کارڈ <INSURANCE_NUMBER_1>",
    ]
    assert [res.text for res in m.mask_batch(texts)] == expected
    assert [m.mask(text).text for text in texts] == expected
