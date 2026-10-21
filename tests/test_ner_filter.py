"""How model detections are filtered and trimmed (0.1.5). Runs without the models: a fake
pipeline returns the spans the real models produced on comments like these."""

from __future__ import annotations

import re

import pytest

from cloakix.languages import LANGUAGES
from cloakix.ner.transformers_ner import TransformersNerRecognizer
from cloakix.normalize import fold
from cloakix.recognizers.base import AnalysisInput, ContextMatcher
from cloakix.segments import script_segments

_TAG = re.compile(r"\[([^\]]+)\]|\{([^}]+)\}")


def _untag(tagged: str, score: float = 0.95) -> tuple[str, list[dict[str, object]]]:
    """``"[Ahmed] from {Dubai}"`` -> text plus a person and a location prediction."""
    text, predictions, last = "", [], 0
    for m in _TAG.finditer(tagged):
        text += tagged[last : m.start()]
        word = m.group(1) or m.group(2)
        label = "LOC" if m.group(2) else ("PERS" if re.search("[ء-ي]", word) else "PER")
        predictions.append({"entity_group": label, "start": len(text), "score": score})
        text += word
        predictions[-1]["end"] = len(text)
        last = m.end()
    return text + tagged[last:], predictions


def model_spans(lang: str, tagged: str, score: float = 0.95) -> list[str]:
    text, predictions = _untag(tagged, score)
    pack = LANGUAGES[lang]
    assert pack.ner_model is not None
    recognizer = TransformersNerRecognizer(
        pack.ner_model,
        ignore=pack.ner_ignore,
        common_words=pack.ner_common_words,
        name_like_words=pack.ner_name_like_words,
        vocabulary=pack.ner_vocabulary,
        non_name_patterns=pack.ner_non_name_patterns,
    )
    # The whole text is one segment here, so chunk offsets equal text offsets.
    recognizer._pipe = lambda chunk: [p for p in predictions if chunk == text]
    data = AnalysisInput(text, fold(text), ContextMatcher({}), script_segments(text))
    return [text[d.start : d.end] for d in recognizer.analyze(data)]


@pytest.mark.parametrize(
    "tagged",
    [
        "the nurse [didn]'[t] give me the medicine",
        "[Im] not happy, the doctor never [showed] up",
        "the staff [behavior] was bad and they [informed] me late",
        "the doctor [recommended] surgery [because] it [doesn]'t help",
        "[The] doctor [ever] came? [give] me my file",
        "thank [God] and [Allah] bless the nurses",
        "[Inshallah] next time better",
        "the doctor [said] wait",
        "waited in the [ER] for hours",
    ],
)
def test_english_common_words_are_not_names(tagged: str) -> None:
    assert model_spans("en", tagged) == []


@pytest.mark.parametrize(
    "tagged, names",
    [
        ("[Im Ahmed]'s father", ["Ahmed"]),
        ("[Ahmed showed] me the results", ["Ahmed"]),
        ("Dr. [Said Al-Ghamdi] explained everything", ["Said Al-Ghamdi"]),
        ("[Abd Allah] helped me", ["Abd Allah"]),
        ("nurse [Joy] was very helpful", ["Joy"]),
        ("I came with [John Smith] from {Dubai}", ["John Smith", "Dubai"]),
    ],
)
def test_english_names_are_kept_and_trimmed(tagged: str, names: list[str]) -> None:
    assert model_spans("en", tagged) == names


@pytest.mark.parametrize(
    "tagged, names",
    [
        ("الدكتور [علي ممتاز]", ["علي"]),
        ("الدكتور [علي ممتاز جدا]", ["علي"]),
        ("الدكتور [وليد ممتاز]", ["وليد"]),
        ("الدكتورة [نورة زينة] وايد", ["نورة"]),
        ("الدكتور [خالد متعاون]", ["خالد"]),
        ("الممرضة [نورة سيئة] في التعامل", ["نورة"]),
        ("[شكرا خالد] على كل شي", ["خالد"]),
        ("شكرا [عبد الله]", ["عبد الله"]),  # "الله" after a connector is part of the name
        ("الدكتور [محمد على] طول ما يرد", ["محمد"]),  # "على" (on) is trimmed ...
        ("اسم المريض [محمد علي]", ["محمد علي"]),  # ... the name "علي" is not
        ("الممرضة [لطيفة] جدا", ["لطيفة"]),  # spelled like a name: left to the model
    ],
)
def test_arabic_person_spans_are_trimmed(tagged: str, names: list[str]) -> None:
    assert model_spans("ar", tagged) == names


@pytest.mark.parametrize("tagged", ["الدكتور [ممتاز] جدا", "[الله] يعطيهم العافية"])
def test_arabic_common_words_are_not_names(tagged: str) -> None:
    assert model_spans("ar", tagged) == []


# -- 0.1.6: greetings, Gulf services, everyday words, unsure lone words -----------------------


@pytest.mark.parametrize(
    "tagged",
    [
        "[Assalamualaikum], the doctor was very kind",
        "[Asalamu] [alaikum] nurse, thank you",
        "[Alhumdulillah] good service",
        "[Alhamdolillah] everything fine",
        "[jazakallah] [khair] to all staff",
        "thanks to the [Almighty]",
        "[Shokran] for the care",
        "[iam] happy with the service",
        "[Wasfaty] app not working",
        "complained to [MOH] and [Bupa]",
        "[Tawuniya] approval took 3 days",
    ],
)
def test_greetings_and_gulf_services_are_not_names(tagged: str) -> None:
    assert model_spans("en", tagged) == []


def test_lowercase_everyday_word_is_not_a_name() -> None:
    assert model_spans("en", "the patient [missed] the appointment") == []


def test_capitalised_everyday_word_needs_a_confident_model() -> None:
    assert model_spans("en", "[Missed] appointment twice", score=0.6) == []
    assert model_spans("en", "nurse [Grace] was kind", score=0.6) == ["Grace"]  # a given name


def test_unsure_lone_word_is_not_a_name() -> None:
    assert model_spans("en", "[Vgood]", score=0.68) == []
    assert model_spans("en", "[Excellant]", score=0.7) == []
    assert model_spans("en", "[Ahmed]", score=0.99) == ["Ahmed"]  # "who helped you?" "Ahmed"


def test_names_stay_masked() -> None:
    assert model_spans("en", "thanks to [Salman] and [Fatima]") == ["Salman", "Fatima"]
    assert model_spans("en", "[Salam], nurse [Hind] helped me") == ["Salam", "Hind"]
