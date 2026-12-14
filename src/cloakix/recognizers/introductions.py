"""Bounded name extraction after an introduction or honorific."""

from __future__ import annotations

import re

from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer

_SPACE = re.compile(r"[ \t]+")


class IntroductionRecognizer(Recognizer):
    """Read up to four words, stopping at punctuation, a verb or another label."""

    def __init__(
        self,
        name: str,
        cue: re.Pattern[str],
        word: re.Pattern[str],
        stopwords: frozenset[str],
        score: float = 0.8,
    ) -> None:
        self.name = name
        self.cue = cue
        self.word = word
        self.stopwords = stopwords
        self.score = score

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        out = []
        for cue in self.cue.finditer(data.text):
            start = pos = end = cue.end()
            for _ in range(4):
                word = self.word.match(data.text, pos)
                if not word or word.group().casefold() in self.stopwords:
                    break
                end = word.end()
                space = _SPACE.match(data.text, end)
                if not space:
                    break
                pos = space.end()
            if end > start:
                out.append(Detection("PERSON", start, end, self.score, self.name))
        return out


class SubjectNameRecognizer(Recognizer):
    """Find a multiword subject before a specific verb phrase or possessive.

    Require a clause boundary and two to four complete words. Try the shortest
    subject first so an optional time or place in the predicate stays visible.
    """

    def __init__(
        self,
        name: str,
        word: re.Pattern[str],
        stopwords: frozenset[str],
        time: str,
        predicate: str,
    ) -> None:
        self.name = name
        self.stopwords = stopwords
        self.pattern = re.compile(
            rf"(?:^|(?<=[.!?۔؟।،,;:]))[ \t]{{0,32}}(?:(?:{time})[ \t]+)?"
            rf"(?P<subject>{word.pattern}(?:[ \t]+{word.pattern}){{1,3}}?)"
            rf"(?=[ \t]+(?:(?:{time})[ \t]+)?(?:{predicate})(?![\w\u0900-\u0963]))",
            re.MULTILINE | re.IGNORECASE,
        )

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        return [
            Detection("PERSON", *match.span("subject"), 0.65, self.name)
            for match in self.pattern.finditer(data.text)
            if not self.stopwords.intersection(match["subject"].casefold().split())
        ]
