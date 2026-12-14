import pytest

from cloakix import ENTITIES, EntityInfo, Masker, RecognizerPack
from cloakix.recognizers.base import Detection, Pattern, PatternRecognizer, Recognizer

BADGE = RecognizerPack(
    entities=[EntityInfo("BADGE", "Staff badge")],
    context={"BADGE": ["badge", "بطاقة"]},
    recognizers=lambda: [
        PatternRecognizer(
            "staff_badge", "BADGE", [Pattern(r"\bB[0-9]{4}\b", 0.25)], context_key="BADGE"
        )
    ],
    priority_before={"BADGE": "ID_NUMBER"},
)


def test_isolated_pack():
    custom = Masker(ner=False, custom_packs=[BADGE])
    assert custom.mask("badge B1234").text == "badge <BADGE_1>"
    assert custom.mask("بطاقة B۱۲۳۴").text == "بطاقة <BADGE_1>"
    assert custom.mask("B1234").text == "B1234"
    assert "BADGE" not in ENTITIES
    assert Masker(ner=False).mask("badge B1234").text == "badge B1234"
    assert not Masker(ner=False, custom_packs=[BADGE], keep=["badge"]).analyze("badge B1234")
    with pytest.raises(TypeError):
        custom.entity_catalog["BADGE"] = EntityInfo("X", "X")


def test_injected_api_catalog():
    from fastapi.testclient import TestClient

    from cloakix.api.app import create_app

    body = {"text": "Z9", "known": {"BADGE": ["Z9"]}}
    with TestClient(create_app(Masker(ner=False, custom_packs=[BADGE]))) as client:
        assert "BADGE" in {e["name"] for e in client.get("/v1/entities").json()}
        assert client.post("/v1/mask", json=body).json()["masked_text"] == "<BADGE_1>"
    with TestClient(create_app(Masker(ner=False))) as other:
        assert other.post("/v1/mask", json=body).status_code == 422


def test_priority_and_projection():
    def patterns():
        return [
            PatternRecognizer("staff", "BADGE", [Pattern("ffi", 0.8)]),
            PatternRecognizer("person", "PERSON", [Pattern("ffi", 0.8)]),
            PatternRecognizer("one", "PERSON", [Pattern("ff", 0.9)]),
            PatternRecognizer("two", "LOCATION", [Pattern("i", 0.7)]),
        ]

    custom = RecognizerPack(
        entities=BADGE.entities, recognizers=patterns, priority_before={"BADGE": "PERSON"}
    )
    assert Masker(ner=False, custom_packs=[custom]).mask("ffi").text == "<PERSON_1>"
    equal = RecognizerPack(
        entities=BADGE.entities,
        recognizers=lambda: patterns()[:2],
        priority_before={"BADGE": "PERSON"},
    )
    assert Masker(ner=False, custom_packs=[equal]).mask("ffi").text == "<BADGE_1>"
    split = RecognizerPack(recognizers=lambda: patterns()[2:])
    assert Masker(ner=False, custom_packs=[split]).mask("ﬃ").text == "<PERSON_1>"


@pytest.mark.parametrize(
    "pack",
    [
        RecognizerPack(entities=[EntityInfo("PERSON", "duplicate")]),
        RecognizerPack(entities=[EntityInfo("bad/type", "invalid")]),
        RecognizerPack(priority_before={"PERSON": "PHONE"}),
        RecognizerPack(recognizers=BADGE.recognizers),
    ],
)
def test_reject_invalid_pack(pack):
    with pytest.raises(ValueError):
        Masker(ner=False, custom_packs=[pack])


def test_bad_detector():
    class Bad(Recognizer):
        def analyze(self, data):
            return [Detection("PERSON", 0, len(data.text) + 1, 0.9, "broken")]

    with pytest.raises(ValueError, match="Invalid custom detection"):
        Masker(ner=False, custom_packs=[RecognizerPack(recognizers=lambda: [Bad()])]).mask("text")
