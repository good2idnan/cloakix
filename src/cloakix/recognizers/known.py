"""Mask values you already know, e.g. the patient's name and MRN from your database.

This is the most reliable detection method: when a comment is linked to a patient,
pass their details and every occurrence is masked, whatever its format.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from cloakix.normalize import fold, normalize
from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer
from cloakix.recognizers.names import AR_NAME_CONNECTORS

_WORD_CHARS = r"\w\u0300-\u036f\u0900-\u0903\u093a-\u094f\u0962-\u0963"
# An Arabic value can follow one attached prefix, as in "ومحمد".
_START = rf"(?:(?<![{_WORD_CHARS}])|(?<=(?<![{_WORD_CHARS}])[وفبكل])(?=[ء-ي]))"
_END = rf"(?![{_WORD_CHARS}])"
_EN_CONNECTORS = frozenset(["bin", "bint", "ibn", "al", "el", "abu", "abd", "abdul"])


def _value_pattern(folded: str) -> str:
    digits = [c for c in folded if c.isdigit()]
    if len(digits) >= 4 and len(digits) >= 0.6 * len(re.sub(r"\W", "", folded)):
        # Mostly numeric: allow any separators between characters ("055 123-4567").
        chars = [c for c in folded if c.isalnum()]
        return r"[\s\-./]?".join(re.escape(c) for c in chars)
    return r"\s+".join(re.escape(part) for part in folded.split())


class KnownValuesRecognizer(Recognizer):
    name = "known_value"

    def __init__(self, values: Mapping[str, Iterable[str]], split_names: bool = True) -> None:
        # One combined pattern per entity type: a single pass over the text, however many
        # values are given. Longer values come first so a full name wins over its parts.
        self._patterns: list[tuple[str, re.Pattern[str]]] = []
        for entity_type, items in values.items():
            candidates: set[str] = set()
            for value in items:
                folded = fold(normalize(value).text).strip()
                if not folded:
                    continue
                candidates.add(folded)
                if split_names and entity_type.upper() == "PERSON":
                    for part in folded.split():
                        if (
                            len(part) >= 3
                            and part not in AR_NAME_CONNECTORS
                            and part not in _EN_CONNECTORS
                        ):
                            candidates.add(part)
            if candidates:
                ordered = sorted(candidates, key=len, reverse=True)
                alternatives = "|".join(_value_pattern(value) for value in ordered)
                self._patterns.append(
                    (entity_type.upper(), re.compile(rf"{_START}(?:{alternatives}){_END}"))
                )

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        out = []
        for entity_type, regex in self._patterns:
            for m in regex.finditer(data.folded):
                out.append(Detection(entity_type, m.start(), m.end(), 1.0, self.name))
        return out
