import pytest

from cloakix import Masker
from cloakix.normalize import normalize
from cloakix.segments import script_segments

LANGS = ("ar", "en", "ur")


def routes(text, hint=None):
    return [(text[a:b], lang) for a, b, lang in script_segments(text, LANGS, hint)]


def test_shared_script_and_unknown():
    assert routes("عمر") == [("عمر", "und")]
    assert script_segments("میرا نام")[0][2] == "und"
    assert [s[2] for s in script_segments("اسمي خالد میرا نام علی")] == ["ar", "und"]
    assert routes("اسمي خالد میرا نام علی", "ur") == [("اسمي خالد", "ar"), ("میرا نام علی", "ur")]
    assert routes("مریض کا نام حمزہ") == [("مریض کا نام حمزہ", "ur")]
    assert routes("عمر", "ur") == [("عمر", "ur")]
    assert routes("اسمي عمر، میرا نام علی ہے۔") == [("اسمي عمر،", "ar"), ("میرا نام علی ہے۔", "ur")]
    assert routes("اسمي خالد میرا نام علی") == [("اسمي خالد", "ar"), ("میرا نام علی", "ur")]
    assert routes("Mera naam Sara hai. Call me.") == [
        ("Mera naam Sara hai.", "ur-Latn"),
        ("Call me.", "en"),
    ]
    assert routes("Évaسارة") == [("Éva", "en"), ("سارة", "ar")]
    assert routes("देवी 中文", "ur") == [("देवी", "und"), ("中文", "und")]
    assert script_segments("देवी", ("hi",)) == ((0, 4, "hi"),)
    assert routes("०१२ 345") == []


def test_disabled_hint_and_empty_batch():
    m = Masker(ner=False)
    with pytest.raises(ValueError, match="enabled"):
        m.mask("x", language_hint="ur")
    with pytest.raises(ValueError, match="enabled"):
        m.mask_batch([], language_hint="hi")


def test_offsets_and_boundaries():
    text = "١۲३４ﬃ"
    norm = normalize(text)
    assert norm.text == "1234ffi"
    assert norm.to_original(4, 6) == norm.to_original(6, 7) == (4, 5)
    m = Masker(ner=False)
    for name in ("José García", "José García"):
        text = f"Dr. {name} called."
        result = m.mask(text)
        assert result.text == "Dr. <PERSON_1> called."
        assert text[result.entities[0].start : result.entities[0].end] == name
    assert m.mask("सीमा सीमाओं", known={"PERSON": ["सीमा"]}).text == "<PERSON_1> सीमाओं"
    assert m.mask("علی علیم", known={"PERSON": ["علی"]}).text == "<PERSON_1> علیم"
    assert m.mask("☎ +९१ ९८७६५ ४३२१०").text == "☎ <PHONE_1>"


def test_hint_api():
    from fastapi.testclient import TestClient

    from cloakix.api.app import create_app

    with TestClient(create_app(Masker(ner=False))) as client:
        for path in ("mask", "mask/batch", "analyze"):
            body = {"texts": ["Hello"]} if path.endswith("batch") else {"text": "Hello"}
            url = f"/v1/{path}"
            assert client.post(url, json={**body, "language_hint": "en"}).status_code == 200
            assert client.post(url, json={**body, "language_hint": "ur"}).status_code == 422
