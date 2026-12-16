"""Plug-in packs: languages, regions (countries) and domains (industries).

Adding a country, language or industry means adding one pack file and registering it;
the core engine does not change.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from cloakix.entities import EntityInfo
from cloakix.ner.spec import NerModelSpec
from cloakix.recognizers.base import Recognizer
from cloakix.recognizers.phone import PhoneRule

ContextTerms = Mapping[str, Sequence[str]]


def _no_recognizers() -> list[Recognizer]:
    return []


@dataclass(frozen=True)
class RecognizerPack:
    """Trusted extensions scoped to one Masker. Tie priorities target built-in types."""

    entities: Sequence[EntityInfo] = ()
    recognizers: Callable[[], list[Recognizer]] = _no_recognizers
    context: ContextTerms = field(default_factory=dict)
    priority_before: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LanguagePack:
    """Words and models for one language.

    ``context`` maps a context key (e.g. ``"PHONE"``, ``"MRN"``) to words that, when found
    near a candidate value, raise its score.
    ``ner_ignore`` lists words the NER model sometimes mistakes for names or places
    (e.g. "ER", "Iqama", "الملك"); a model detection made only of these words is dropped.
    ``ner_common_words`` are everyday words that are never names ("because", "didn", "Allah",
    "ممتاز"): they are trimmed from both ends of a model's person span ("علي ممتاز" -> "علي"),
    and a detection made only of them is dropped. ``ner_name_like_words`` count as common
    words only when written in lower case ("said", but not "Said").
    ``ner_vocabulary`` is a dictionary of everyday words: a one-word model detection of such a
    word is dropped when written in lower case, or when the model is not sure ("Missed").
    ``ner_non_name_patterns`` are regular expressions for whole words that are never names
    (greeting and religious spellings such as "assalamualaikum", chat shorthand such as "vgood").
    ``ner_org_heads`` start organization names that contain a person's name ("مستشفى"): a
    model person span after one, optionally after ``ner_org_honorifics`` ("مستشفى الشيخ"),
    becomes ``ORGANIZATION``. A person span after ``ner_public_titles`` ("ولي العهد الأمير")
    becomes ``PUBLIC_FIGURE``, so callers can keep it. ``ner_restore_case`` lets the model see
    a short lower-case run of this language inside other text with capital letters, so
    "تم رفع الطلب لـ lina saleh" finds the name; such a span needs a confident score.
    """

    code: str
    name: str
    context: ContextTerms
    recognizers: Callable[[], list[Recognizer]] = _no_recognizers
    ner_model: NerModelSpec | None = None
    ner_ignore: Sequence[str] = ()
    ner_common_words: Sequence[str] = ()
    ner_name_like_words: Sequence[str] = ()
    ner_vocabulary: frozenset[str] = frozenset()
    ner_non_name_patterns: Sequence[str] = ()
    ner_org_heads: Sequence[str] = ()
    ner_org_honorifics: Sequence[str] = ()
    ner_public_titles: Sequence[str] = ()
    ner_restore_case: bool = False


@dataclass(frozen=True)
class RegionPack:
    """Identifier formats and city names for one country.

    ``cities`` may mix Arabic and English spellings. Avoid names that are also common
    words (e.g. "العين" = "the eye"), which would be masked everywhere.
    """

    code: str
    name: str
    phone_rules: Sequence[PhoneRule] = ()
    recognizers: Callable[[], list[Recognizer]] = _no_recognizers
    cities: Sequence[str] = ()


@dataclass(frozen=True)
class DomainPack:
    """Identifiers and context words for one industry, per language."""

    code: str
    name: str
    context: Mapping[str, ContextTerms] = field(default_factory=dict)
    recognizers: Callable[[], list[Recognizer]] = _no_recognizers
