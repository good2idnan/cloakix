"""Names that only a label identifies, such as the cell beside or below "Patient name"."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from cloakix.gateway.policy import Decision
from cloakix.languages import ar
from cloakix.languages.en import ENGLISH_WORDS, FORM_WORDS, GIVEN_NAMES_EN
from cloakix.normalize import fold
from cloakix.recognizers.names import is_name_label

from ._core import Run

_EVERYDAY = ENGLISH_WORDS - frozenset(GIVEN_NAMES_EN)
_COMMON = {fold(word) for word in [*ar.COMMON_WORDS, *ar.NAME_STOPWORDS, *_EVERYDAY, *FORM_WORDS]}
# "Name" can also be the title of a list of medicines. These titles beside it mean people.
_PERSONAL = re.compile(
    r"\b(phone|mobile|tel|mrn|file|id|iqama|passport|age|gender|sex|dob|birth|nationality|email"
    r"|insurance|patient|جوال|الجوال|هاتف|الهاتف|الملف|الهويه|الاقامه|العمر|الجنس|الجنسيه|الميلاد"
    r"|البريد|المريض|التامين)\b"
)


def heads_people(title: str, row: Iterable[str]) -> bool:
    """Is this the title of a column with people, given all titles in its row?"""
    if fold(title).strip(" :：") in ("name", "الاسم"):
        return any(_PERSONAL.search(fold(other)) for other in row)
    return is_name_label(title)


def can_be_name(text: str) -> bool:
    """Rule out other titles, everyday words and short forms such as "ECG"."""
    words = re.findall(r"[^\W\d_]+", text)
    return (
        0 < len(words) <= 12
        and not is_name_label(text)
        and any(word.lower() not in _EVERYDAY for word in words)
        and not (len(words) == 1 and words[0].isupper() and len(words[0]) < 4)
    )


def whole_name(text: str, end: int) -> int:
    """Add the last words of a short cell, such as an unusual family name."""
    if len(re.findall(r"\w+", text)) <= 5:
        for m in re.compile(r"[ \t]+([^\W\d_][^\W\d_'’\-]*)").finditer(text, end):
            if m.start() != end or fold(m.group(1)) in _COMMON:
                break
            end = m.end()
    return end


def labelled_names(run: Run, labels: Iterable[str], text: str) -> list[Decision]:
    """Find names in a text that has its label elsewhere."""
    if can_be_name(text):
        for label in labels:
            start = label.rstrip(" :：\n") + ": "
            found = [
                replace(
                    d,
                    start=max(d.start - len(start), 0),
                    end=whole_name(text, d.end - len(start)),
                )
                for d in run.decide(start + text)
                if d.primary == "PERSON" and d.end > len(start)
            ]
            if found:
                return found
    return []
