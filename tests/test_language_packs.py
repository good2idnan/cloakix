"""Regression coverage for the opt-in shared model and six language packs."""

import json

import pytest
from fastapi.testclient import TestClient

from cloakix import Masker
from cloakix.api.app import create_app, masker_from_env
from cloakix.cli import main
from cloakix.ner import multilingual
from cloakix.segments import script_segments

LANGUAGES = ("ur", "ur-Latn", "hi", "fr", "de", "es")


@pytest.mark.parametrize(
    "lang,source,value",
    [
        ("ur", "ہسپتال کا رجسٹریشن نمبر ٤٣٦٨١ ہے۔", "٤٣٦٨١"),
        ("ur-Latn", "Mera naam Fatima Noor hai.", "Fatima Noor"),
        ("ur-latn", "Mera naam ahsan baig hai.", "ahsan baig"),
        ("hi", "डॉ. रीमा त्रिपाठी से मिलें।", "रीमा त्रिपाठी"),
        ("hi", "मेरा नाम विवेक शर्मा है।", "विवेक शर्मा"),
        ("fr", "Je m'appelle Marie-Claire D'Aubigné.", "Marie-Claire D'Aubigné"),
        ("fr", "Mme Claire de la Roche vient.", "Claire de la Roche"),
        ("fr", "Nom : Béatrice Martin", "Béatrice Martin"),
        ("de", "Mein Name ist Karl von der Berg.", "Karl von der Berg"),
        ("de", "Ich heiße Jürgen Groß.", "Jürgen Groß"),
        ("es", "Me llamo Sofía del Campo López.", "Sofía del Campo López"),
        ("es", "Dra. María José Pérez Ortiz", "María José Pérez Ortiz"),
    ],
)
def test_individual_packs_preserve_full_spans(lang, source, value):
    result = Masker(languages=[lang], regions=[], ner=False).mask(
        source, operator="redact", language_hint=lang
    )
    (entity,) = result.entities
    assert source[entity.start : entity.end] == value
    assert result.text == source.replace(value, "[REDACTED]")


@pytest.mark.parametrize(
    "lang,label,entity",
    [
        ("ur-Latn", "file ka number", "MRN"),
        ("ur", "بیمہ نمبر", "INSURANCE_NUMBER"),
        ("hi", "फ़ाइल नंबर", "MRN"),
        ("fr", "numéro de dossier", "MRN"),
        ("de", "Versicherungsnummer", "INSURANCE_NUMBER"),
        ("es", "historia clínica", "MRN"),
    ],
)
def test_healthcare_language_and_domain_are_independent(lang, label, entity):
    m = Masker(languages=[lang], regions=[], ner=False)
    text = f"{label} : ४८९२५"
    assert m.mask(text).text == f"{label} : <{entity}_1>"
    assert not Masker(languages=[lang], regions=[], ner=False, domains=[]).analyze(text)


@pytest.mark.parametrize(
    "text",
    [
        "Doctor bohat achay hain.",
        "Doctor bahut ache hain.",
        "آپ کا نام کیا ہے؟",
        "मेरा नाम क्या है?",
        "Le docteur est absent.",
        "Frau und Kind",
        "El doctor está aquí.",
        "Patient has no symptoms.",
    ],
)
def test_ordinary_phrases_survive_mixed_rules(text):
    assert Masker(languages=["en", *LANGUAGES], ner=False).mask(text).text == text


def test_script_switches_and_hints():
    text = "मेरा नाम रवि है। Je m'appelle Marc. Ich heiße Ute. Me llamo Sara. Mera naam Ali hai."
    assert [lang for _, _, lang in script_segments(text, LANGUAGES)] == [
        "hi",
        "fr",
        "de",
        "es",
        "ur-Latn",
    ]
    assert script_segments("Ana García", LANGUAGES, "es")[0][2] == "es"
    assert script_segments("Hina Malik kal aayengi.", ("ur", "en"))[0][2] == "ur-Latn"
    assert script_segments("Clara", ("fr", "de"))[0][2] == "mul"
    assert script_segments("नाम", ("hi", "de"), "de")[0][2] == "hi"
    assert not Masker(languages=["ur-Latn"], ner=False).analyze("میرا نام زین ہے۔")


def test_multilingual_opt_in_and_cli(capsys):
    with pytest.raises(ValueError, match="multilingual_ner"):
        Masker(languages=["ur"], ner=False, multilingual_ner=True)
    with pytest.raises(ValueError, match="multilingual_ner"):
        Masker(languages=["en"], multilingual_ner=True)
    assert not Masker(languages=LANGUAGES).ner_enabled
    assert (
        main(["mask", "--json", "--languages", "fr", "--no-ner", "Je m’appelle Loïc Petit."]) == 0
    )
    assert json.loads(capsys.readouterr().out)["masked_text"] == "Je m’appelle <PERSON_1>."


def test_api_config(monkeypatch):
    monkeypatch.setenv("CLOAKIX_LANGUAGES", "hi,fr,de,es,ur-Latn")
    monkeypatch.setenv("CLOAKIX_NER", "false")
    with TestClient(create_app(masker_from_env())) as client:
        response = client.post(
            "/v1/mask", json={"text": "Mera naam Sameer hai.", "language_hint": "ur-Latn"}
        )
        assert response.json()["masked_text"] == "Mera naam <PERSON_1> hai."
        assert (
            client.post("/v1/analyze", json={"text": "hi", "language_hint": "ur"}).status_code
            == 422
        )


def test_shared_model_routes_once_and_preserves_marks(monkeypatch):
    from cloakix import masker as masker_module

    monkeypatch.setattr(masker_module.importlib.util, "find_spec", lambda name: True)
    m = Masker(languages=LANGUAGES, ner=True, multilingual_ner=True)
    (shared,) = m._ner
    assert shared.spec == multilingual.MODEL
    assert shared.languages.issuperset(LANGUAGES)

    def predict(text):
        return [{"start": 0, "end": 1, "score": 0.98, "entity_group": "PER"}]

    shared._pipe = predict
    for name in ("रश्मि", "Hélène", "Niño", "حمزہ"):
        assert m.mask(name).text == "<PERSON_1>"
    assert not m.analyze("東京")
    assert m.mask("Hina Malik kal aayengi.").text == "<PERSON_1> kal aayengi."


def test_split_model_names_keep_joiners():
    m = Masker(ner=False, languages=[])
    assert m.mask("Jean-Pierre", known={"PERSON": ["Jean", "Pierre"]}).text == "<PERSON_1>"
    assert script_segments("حسن رضا", ("ur", "ar"), shared_ner=True)[0][2] == "mul"
    assert script_segments("東京", ("ur", "ar"), shared_ner=True)[0][2] == "und"


@pytest.mark.ner
def test_real_shared_model_offline_batch(monkeypatch, capsys):
    m = Masker(languages=LANGUAGES, ner=True, multilingual_ner=True).load()
    texts = [
        "Luc Moreau a appelé.",
        "Markus Bauer hat angerufen.",
        "Pedro López llamó ayer.",
        "سارہ خان کل آئیں گی۔",
        "Shahid Abbas ne phone kiya.",
        "समीरा खान ने फोन किया।",
    ]
    results = m.mask_batch(texts)
    for text, result in zip(texts, results, strict=True):
        assert result.text == m.mask(text).text
        assert any(e.type == "PERSON" and e.recognizer == "ner_mul" for e in result.entities)

    assert main(["download-models", "--languages", "fr,de,es", "--multilingual-ner"]) == 0
    capsys.readouterr()
    assert main(["mask", "--languages", "fr", "--multilingual-ner", "--json", texts[0]]) == 0
    assert json.loads(capsys.readouterr().out)["masked_text"] == results[0].text
    monkeypatch.setenv("CLOAKIX_LANGUAGES", ",".join(LANGUAGES))
    monkeypatch.setenv("CLOAKIX_MULTILINGUAL_NER", "true")
    with TestClient(create_app(masker_from_env())) as client:
        response = client.post("/v1/mask/batch", json={"texts": texts})
        assert response.status_code == 200
        assert [row["masked_text"] for row in response.json()["results"]] == [
            result.text for result in results
        ]
